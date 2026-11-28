"""Run the staged text research pipeline for one saved channel post. No trading."""
import argparse,json,os,time,urllib.request,urllib.parse,hashlib,subprocess
from pathlib import Path
from bot.event_semantics import semantic_review
from bot.staged_events import VERSION,DETECT_SYSTEM,DETECT_SCHEMA,FACT_SYSTEM,FACT_SCHEMA,numbered_lines,ground_detection,ground_facts,assemble,literal_review


def analyze(dataset,channel_id,message_id):
    from bot.config import MODEL_BASE_URL,MODEL_API_KEY,MODEL_NAME
    base=MODEL_BASE_URL.rstrip('/')+'/'
    url=urllib.parse.urlparse(base)
    if url.hostname not in ['localhost','127.0.0.1','::1'] or url.scheme not in ['http','https']:
        raise ValueError('Research client requires a configured localhost endpoint')
    records=[json.loads(x) for x in (Path(dataset)/'messages.jsonl').read_text().splitlines()]
    matches=[x for x in records if x['channel_id']==channel_id and x['message_id']==message_id]
    if len(matches)!=1:raise ValueError('Unique channel/message identity required')
    post=matches[0];caption=post['text'];media=bool(post.get('has_photo') or post.get('image'))
    if not caption.strip():return {'status':'needs_media_review','channel_id':channel_id,'message_id':message_id,'execution_allowed':False}
    stages={}
    def request(name,system,schema,payload,tokens):
        if subprocess.check_output(['/usr/sbin/sysctl','-n','kern.memorystatus_vm_pressure_level'],text=True).strip()!='1':raise RuntimeError('Memory pressure')
        body={'model':MODEL_NAME,'messages':[{'role':'system','content':system},{'role':'user','content':json.dumps(payload,ensure_ascii=False)}],'temperature':0,'seed':42,'max_tokens':tokens,'cache_prompt':True,'chat_template_kwargs':{'enable_thinking':False},'response_format':{'type':'json_schema','json_schema':{'name':'research_events','strict':True,'schema':schema}}}
        q=urllib.request.Request(base+'chat/completions',data=json.dumps(body).encode(),headers={'Authorization':'Bearer '+MODEL_API_KEY,'Content-Type':'application/json'});t=time.monotonic()
        with urllib.request.urlopen(q,timeout=65) as f:response=json.load(f)
        choice=response['choices'][0];stages[name]={'raw_content':choice['message']['content'],'finish_reason':choice.get('finish_reason'),'wall_s':time.monotonic()-t,'usage':response.get('usage'),'timings':response.get('timings')}
        if choice.get('finish_reason')!='stop':raise RuntimeError('Incomplete extraction')
        return json.loads(choice['message']['content'])
    started=time.monotonic();detector=request('detection',DETECT_SYSTEM,DETECT_SCHEMA,{'caption_lines':numbered_lines(caption)},850);d=ground_detection(detector,caption);facts={'facts':[]}
    if d['events']:
        try:
            rawfacts=request('facts',FACT_SYSTEM,FACT_SCHEMA,{'caption_lines':numbered_lines(caption),'detected_events':[dict(event_index=i,**event) for i,event in enumerate(d['events'])]},1500);facts=ground_facts(rawfacts,caption)
        except Exception as error:
            stages['fact_failure']={'error_type':type(error).__name__}

    reviewed=literal_review(assemble(d,facts,caption),caption)
    if 'fact_failure' in stages:
        reviewed['validation']['issues'].append('fact_stage_failed_detection_retained');reviewed['validation']['valid']=False
    return {'semantic_review':semantic_review(reviewed['extraction']),'status':'research_review','channel_id':channel_id,'message_id':message_id,'version':VERSION,'caption_sha256':hashlib.sha256(caption.encode()).hexdigest(),'date':post['date'],'edited_at':post.get('edited_at'),'reply_to_message_id':post.get('reply_to_message_id'),'raw_stages':stages,'grounded_detection':d,'review':reviewed,'wall_s':time.monotonic()-started,'image_not_processed':media,'human_review_required':True,'execution_allowed':False}


def main():
    os.umask(0o077);p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dataset',required=True);p.add_argument('--channel-id',type=int,required=True);p.add_argument('--message',type=int,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    # Reserve an exclusive file before inference; never overwrite saved artifacts.
    with a.output.open('x') as f:
        try:result=analyze(a.dataset,a.channel_id,a.message)
        except Exception as e:result={'status':'failed','error_type':type(e).__name__,'human_review_required':True,'execution_allowed':False}
        json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps({'status':result['status'],'output':str(a.output),'execution_allowed':False}));return int(result['status']=='failed')

if __name__=='__main__':raise SystemExit(main())
