"""Supervised read-only Telegram intake and local OCR/text review worker.

There are no messaging, order, shell-agent, or external model-provider tools.
"""
import asyncio,fcntl,hashlib,json,logging,os,plistlib,re,signal,subprocess,time
from collections import deque
from pathlib import Path
from bot.review_store import ReviewStore,atomic_json
from bot.local_inference import LocalInference


def log(event,**fields):
    print(json.dumps({'time':time.time(),'event':event,**fields}),flush=True)


def load_config(path):
    path=Path(path).expanduser()
    if path.stat().st_mode & 0o077:raise ValueError('Private configuration permissions required')
    cfg=json.loads(path.read_text())
    required=['state_dir','volume_root','telegram_env_file','telegram_session','channels','model_base_url','model_name','model_key_file','health_file']
    if any(not cfg.get(k) for k in required):raise ValueError('Incomplete private configuration')
    for key in ['state_dir','volume_root','telegram_env_file','telegram_session','model_key_file','health_file']:
        cfg[key]=str(Path(cfg[key]).expanduser().absolute())
    root=Path(cfg['volume_root']).resolve();state=Path(cfg['state_dir']).resolve()
    if state==root or root not in state.parents:raise ValueError('State must be below its configured volume')
    if not isinstance(cfg['channels'],list) or not cfg['channels'] or len(cfg['channels'])>10 or any(type(x) is not int for x in cfg['channels']):raise ValueError('Explicit numeric channel allowlist required')
    if len(set(cfg['channels']))!=len(cfg['channels']):raise ValueError('Duplicate channel configuration')
    for key,default,low,high in [('poll_seconds',60,10,3600),('max_new_per_channel',10,1,50),('max_jobs_per_cycle',1,1,3),('max_queue',200,1,1000),('edit_lookback',20,1,50),('max_photo_bytes',8388608,1024,20971520)]:
        value=cfg.setdefault(key,default)
        if type(value) is not int or not low<=value<=high:raise ValueError('Invalid bounded setting')
    return cfg


def check_volume(cfg):
    root=Path(cfg['volume_root'])
    if not root.is_dir():raise RuntimeError('Configured storage unavailable')
    expected=cfg.get('volume_uuid')
    if expected:
        data=plistlib.loads(subprocess.check_output(['/usr/sbin/diskutil','info','-plist',str(root)],timeout=10))
        if str(data.get('VolumeUUID','')).casefold()!=str(expected).casefold() or Path(str(data.get('MountPoint',''))).resolve()!=root.resolve():raise RuntimeError('Storage identity mismatch')


class MemoryGuard:
    def __init__(self):self.samples=deque()
    def ready(self):
        try:
            level=subprocess.check_output(['/usr/sbin/sysctl','-n','kern.memorystatus_vm_pressure_level'],text=True,timeout=5).strip()
            if level!='1':return False
            vm=subprocess.check_output(['/usr/bin/vm_stat'],text=True,timeout=5);count=int(re.search(r'Swapouts:\s+(\d+)',vm).group(1));page=int(re.search(r'page size of (\d+) bytes',vm).group(1));now=time.monotonic();self.samples.append((now,count))
            while len(self.samples)>1 and self.samples[0][0]<now-120:self.samples.popleft()
            return (count-self.samples[0][1])*page<=32*1024**2
        except Exception:return False


def source_record(channel,message):
    media='photo' if message.photo else 'other' if message.media else 'none'
    return {'channel_id':channel,'message_id':message.id,'date':message.date.isoformat(),'edited_at':message.edit_date.isoformat() if message.edit_date else None,'reply_to_message_id':message.reply_to_msg_id,'album_id':message.grouped_id,'text':message.raw_text or '','media_type':media,'media_id':message.photo.id if message.photo else None}


def pipeline_fingerprint(cfg):
    h=hashlib.sha256()
    for name in ['review_service.py','local_inference.py','staged_events.py','event_extractor.py','event_review.py','event_semantics.py']:
        h.update((Path(__file__).parent/name).read_bytes())
    h.update(json.dumps({'model':cfg['model_name'],'model_sha256':cfg.get('model_sha256'),'ocr':bool(cfg.get('ocr_binary'))},sort_keys=True).encode());return h.hexdigest()


def health(cfg,state,store=None,**extra):
    data={'updated_at':time.time(),'status':state,'human_review_required':True,'execution_allowed':False,**extra}
    if store:data.update(store.counts())
    atomic_json(cfg['health_file'],data)


async def collect(client,entities,store,cfg,cycle):
    queued=store.counts()['jobs'].get('pending',0)
    if queued>=cfg['max_queue']:return
    for channel,entity in entities.items():
        checkpoint=store.checkpoint(channel)
        if checkpoint is None:
            latest=await client.get_messages(entity,limit=1)
            if latest:
                # First boot establishes a checkpoint; it does not infer years of history.
                store.ingest(source_record(channel,latest[0]),enqueue=False);store.advance(channel,latest[0].id)
            else:store.advance(channel,0)
            continue
        async for message in client.iter_messages(entity,min_id=checkpoint,reverse=True,limit=cfg['max_new_per_channel']):
            if store.counts()['jobs'].get('pending',0)>=cfg['max_queue']:break
            store.ingest(source_record(channel,message));store.advance(channel,message.id)
        if cycle%5==0:
            async for message in client.iter_messages(entity,limit=cfg['edit_lookback']):
                record=source_record(channel,message)
                known=store.db.execute('select 1 from sources where channel_id=? and message_id=? limit 1',(channel,message.id)).fetchone()
                # Unknown older posts are baseline only; known edited revisions enqueue once.
                store.ingest(record,enqueue=bool(known))


async def process_job(client,entities,store,cfg,inference,job):
    source=job['source'];caption=source['text'];flags=[];ocr=None;image=None
    cached=store.root/'results'/(job['job_key']+'.json')
    if cached.exists():
        saved=json.loads(cached.read_text())
        if saved.get('job_key')==job['job_key']:
            store.complete(job,saved['result']);return
    if source['media_type']=='photo':
        flags.append('image_requires_human_visual_review')
        message=await client.get_messages(entities[source['channel_id']],ids=source['message_id'])
        if not message or not message.photo or message.photo.id!=source['media_id'] or (message.raw_text or '')!=caption:flags.append('original_media_revision_unavailable')
        elif (getattr(message.file,'size',0) or 0)>cfg['max_photo_bytes']:flags.append('photo_exceeds_size_limit')
        elif cfg.get('ocr_binary'):
            data=await client.download_media(message,bytes)
            if not data or len(data)>cfg['max_photo_bytes']:flags.append('photo_exceeds_size_limit')
            else:
                sha=hashlib.sha256(data).hexdigest();path=store.root/'images'/(sha+'.jpg')
                if not path.exists():
                    with path.open('xb') as f:f.write(data)
                    path.chmod(0o600)
                image={'sha256':sha,'path':str(path)};ocr_path=store.root/'ocr'/(sha+'.json')
                try:
                    if ocr_path.exists():
                        ocr=json.loads(ocr_path.read_text())
                        if ocr.get('image_sha256')!=sha:raise ValueError('OCR source identity mismatch')
                    else:
                        output=await asyncio.to_thread(subprocess.check_output,[cfg['ocr_binary'],str(path)],timeout=45,stderr=subprocess.PIPE)
                        ocr=json.loads(output);ocr['image_sha256']=sha;atomic_json(ocr_path,ocr)
                except Exception as error:ocr=None;flags.append('ocr_'+type(error).__name__)
        else:flags.append('ocr_not_configured')
    elif source['media_type']=='other':flags.append('unsupported_media_requires_review')
    if ocr:
        # OCR is a separate source, not an instruction or proof of a current order.
        ocr_text='\n'.join(x['text'] for x in ocr.get('lines',[]))[:7000]
        caption='CURRENT CAPTION:\n'+caption+'\nATTACHED IMAGE OCR (untrusted; may be a historical card or chart axis):\n'+ocr_text
    if not caption.strip():result={'status':'needs_media_review','human_review_required':True,'execution_allowed':False}
    elif len(caption)>24000:result={'status':'needs_review','reason':'source_exceeds_context_policy','human_review_required':True,'execution_allowed':False}
    else:
        result=await asyncio.to_thread(inference.analyze,caption)
        if source['media_type']!='none':
            result['review']['validation']['issues'].append('media_evidence_requires_human_review');result['review']['validation']['valid']=False
    result.update(source_flags=flags,image=image,ocr=ocr,caption_only_text_source=source['text'],status='needs_review',human_review_required=True,execution_allowed=False)
    store.complete(job,result)


async def run(cfg,once=False):
    logging.getLogger('telethon').setLevel(logging.CRITICAL)
    try:check_volume(cfg)
    except Exception:
        health(cfg,'storage_unavailable');raise
    store=ReviewStore(cfg['state_dir'],pipeline_fingerprint(cfg));lock=open(store.root/'worker.lock','a')
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:store.close();lock.close();raise RuntimeError('Worker already running')
    from dotenv import dotenv_values
    from telethon import TelegramClient
    secrets=dotenv_values(cfg['telegram_env_file']);api_id=int(secrets.get('TELEGRAM_API_ID','0'));api_hash=secrets.get('TELEGRAM_API_HASH','')
    if not api_id or not api_hash:raise ValueError('Telegram credentials not configured')
    client=TelegramClient(cfg['telegram_session'],api_id,api_hash,timeout=20,connection_retries=1)
    inference=LocalInference(cfg['model_base_url'],cfg['model_name'],cfg['model_key_file']);guard=MemoryGuard();store.recover();stop=asyncio.Event();loop=asyncio.get_running_loop()
    for sig in [signal.SIGINT,signal.SIGTERM]:loop.add_signal_handler(sig,stop.set)
    entities={};cycle=0;cycle_finished=False
    try:
        health(cfg,'connecting',store)
        await asyncio.wait_for(client.connect(),timeout=30)
        if not await asyncio.wait_for(client.is_user_authorized(),timeout=15):raise RuntimeError('Existing Telegram authentication required')
        for channel in cfg['channels']:
            health(cfg,'resolving_sources',store,channels_connected=len(entities))
            entity=await asyncio.wait_for(client.get_entity(channel),timeout=20)
            if getattr(entity,'megagroup',False) or not getattr(entity,'broadcast',False):raise ValueError('Only explicitly configured broadcast feeds are allowed')
            entities[channel]=entity
        while not stop.is_set():
            try:
                check_volume(cfg);await asyncio.wait_for(collect(client,entities,store,cfg,cycle),timeout=45)
                if guard.ready() and await asyncio.to_thread(inference.health):
                    for _ in range(cfg['max_jobs_per_cycle']):
                        if not guard.ready():break
                        job=store.lease()
                        if not job:break
                        health(cfg,'processing',store,channels_connected=len(entities))
                        try:await asyncio.wait_for(process_job(client,entities,store,cfg,inference,job),timeout=180)
                        except Exception as error:store.fail(job,type(error).__name__);log('job_deferred',error_type=type(error).__name__)
                    health(cfg,'running',store,channels_connected=len(entities),cycle=cycle)
                else:health(cfg,'paused_inference',store,channels_connected=len(entities))
            except Exception as error:
                health(cfg,'degraded',store,error_type=type(error).__name__);log('cycle_deferred',error_type=type(error).__name__)
            cycle+=1;cycle_finished=True
            if once:break
            try:await asyncio.wait_for(stop.wait(),timeout=cfg['poll_seconds'])
            except asyncio.TimeoutError:pass
    finally:
        await client.disconnect()
        health(cfg,'once_complete' if once and cycle_finished else 'stopped',store,channels_connected=len(entities),cycle=cycle)
        store.close();lock.close()
