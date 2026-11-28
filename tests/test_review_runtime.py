import asyncio,datetime,json,os,tempfile,types,unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch
from bot.review_store import ReviewStore
from bot.review_service import load_config,check_volume,collect,process_job,MemoryGuard
from bot.local_inference import LocalInference


def source(channel=1,message=2,text='Synthetic current caption'):
    return {'channel_id':channel,'message_id':message,'date':'2026-01-01T00:00:00+00:00','edited_at':None,'reply_to_message_id':None,'album_id':None,'text':text,'media_type':'none','media_id':None}

class StoreTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.store=ReviewStore(Path(self.tmp.name)/'state','test-version')
    def tearDown(self):self.store.close();self.tmp.cleanup()
    def test_dedup_and_channel_identity(self):
        self.store.ingest(source());self.store.ingest(source());self.store.ingest(source(channel=2));self.assertEqual(self.store.counts()['jobs']['pending'],2)
    def test_baseline_never_becomes_historical_inference(self):
        self.store.ingest(source(),enqueue=False);self.store.ingest(source(),enqueue=True);self.assertEqual(self.store.counts()['jobs'],{})
        self.store.ingest(source(text='Edited synthetic caption'));self.assertEqual(self.store.counts()['jobs']['pending'],1)
    def test_crash_recovery_and_bounded_retry(self):
        self.store.ingest(source());j=self.store.lease();self.assertEqual(j['attempts'],1);self.store.recover();self.assertEqual(self.store.lease()['attempts'],2)
        self.store.recover();j=self.store.lease();self.store.fail(j,'SyntheticError');self.assertEqual(self.store.counts()['jobs']['failed'],1);self.store.retry_failed();self.assertEqual(self.store.counts()['jobs']['pending'],1)
    def test_old_pipeline_jobs_require_explicit_reprocess(self):
        self.store.ingest(source());self.store.fingerprint='changed-version';self.store.recover();self.assertIsNone(self.store.lease());self.assertEqual(self.store.counts()['jobs']['needs_reprocess'],1)
    def test_tampered_source_is_quarantined_before_inference(self):
        key,revision=self.store.ingest(source());p=self.store.root/'raw'/(revision+'.json');data=json.loads(p.read_text());data['source']['text']='changed';p.write_text(json.dumps(data))
        with self.assertRaises(ValueError):self.store.lease()
        self.assertEqual(self.store.counts()['jobs']['failed'],1)
    def test_monotonic_checkpoint(self):
        self.store.advance(1,10);self.store.advance(1,3);self.assertEqual(self.store.checkpoint(1),10)
    def test_completed_job_is_review_only_and_private(self):
        self.store.ingest(source());j=self.store.lease();self.store.complete(j,{'execution_allowed':False});data=json.loads((self.store.root/'results'/(j['job_key']+'.json')).read_text());self.assertFalse(data['execution_allowed']);self.assertTrue(data['human_review_required']);self.assertEqual(self.store.counts()['jobs']['needs_review'],1);self.assertEqual((self.store.root/'review.sqlite').stat().st_mode&0o777,0o600)

class PolicyTests(unittest.TestCase):
    def test_nonlocal_models_rejected_before_secret_read(self):
        for url in ['https://example.com/v1','http://user:pass@127.0.0.1/v1','http://127.0.0.1/v1?secret=x']:
            with self.assertRaises(ValueError):LocalInference(url,'model','/missing/key')
    def test_missing_volume_does_not_create_replacement(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'missing-drive'
            with self.assertRaises(RuntimeError):check_volume({'volume_root':str(path)})
            self.assertFalse(path.exists())
    def test_private_bounded_config(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);cfg={'state_dir':str(root/'data'),'volume_root':str(root),'telegram_env_file':str(root/'secret.env'),'telegram_session':str(root/'session'),'channels':[1],'model_base_url':'http://127.0.0.1/v1','model_name':'model','model_key_file':str(root/'key'),'health_file':str(root/'health')};p=root/'config.json';p.write_text(json.dumps(cfg));p.chmod(0o600);self.assertEqual(load_config(p)['max_jobs_per_cycle'],1)
            p.chmod(0o644)
            with self.assertRaises(ValueError):load_config(p)
    def test_memory_pressure_and_swap_pause(self):
        guard=MemoryGuard()
        with patch('bot.review_service.subprocess.check_output',return_value='2'):
            self.assertFalse(guard.ready())
        with patch('bot.review_service.subprocess.check_output',side_effect=['1','Mach Virtual Memory Statistics: (page size of 16384 bytes)\nSwapouts: 0.','1','Mach Virtual Memory Statistics: (page size of 16384 bytes)\nSwapouts: 4096.']):
            self.assertTrue(guard.ready());self.assertFalse(guard.ready())

class ProcessingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):self.tmp=tempfile.TemporaryDirectory();self.store=ReviewStore(Path(self.tmp.name)/'state','test')
    async def asyncTearDown(self):self.store.close();self.tmp.cleanup()
    async def test_first_connection_only_seeds_checkpoint(self):
        message=types.SimpleNamespace(id=9,date=datetime.datetime(2026,1,1,tzinfo=datetime.timezone.utc),edit_date=None,reply_to_msg_id=None,grouped_id=None,raw_text='Synthetic baseline',photo=None,media=None)
        client=types.SimpleNamespace(get_messages=AsyncMock(return_value=[message]));await collect(client,{1:object()},self.store,{'max_queue':10},0);self.assertEqual(self.store.checkpoint(1),9);self.assertEqual(self.store.counts()['jobs'],{})
    async def test_text_processing_does_not_touch_telegram(self):
        self.store.ingest(source());job=self.store.lease();client=types.SimpleNamespace(get_messages=AsyncMock(side_effect=AssertionError('Not needed')));inference=types.SimpleNamespace(analyze=lambda caption:{'review':{'validation':{'valid':True,'issues':[]}},'execution_allowed':False})
        await process_job(client,{},self.store,{},inference,job);self.assertEqual(self.store.counts()['jobs']['needs_review'],1);client.get_messages.assert_not_called()
    async def test_changed_photo_revision_not_downloaded_or_guessed(self):
        s=source();s.update(media_type='photo',media_id=100);self.store.ingest(s);job=self.store.lease();client=types.SimpleNamespace(get_messages=AsyncMock(return_value=types.SimpleNamespace(photo=types.SimpleNamespace(id=200))),download_media=AsyncMock());inference=types.SimpleNamespace(analyze=lambda caption:{'review':{'validation':{'valid':True,'issues':[]}},'execution_allowed':False})
        await process_job(client,{1:object()},self.store,{},inference,job);client.download_media.assert_not_called();r=json.loads((self.store.root/'results'/(job['job_key']+'.json')).read_text())['result'];self.assertIn('original_media_revision_unavailable',r['source_flags']);self.assertFalse(r['review']['validation']['valid'])
    async def test_ocr_is_local_cached_and_always_reviewed(self):
        s=source();s.update(media_type='photo',media_id=100);self.store.ingest(s);job=self.store.lease();message=types.SimpleNamespace(photo=types.SimpleNamespace(id=100),raw_text=s['text'],file=types.SimpleNamespace(size=10));client=types.SimpleNamespace(get_messages=AsyncMock(return_value=message),download_media=AsyncMock(return_value=b'synthetic-image'));seen=[]
        def analyze(caption):seen.append(caption);return {'review':{'validation':{'valid':True,'issues':[]}},'execution_allowed':False}
        with patch('bot.review_service.subprocess.check_output',return_value=json.dumps({'lines':[{'text':'Synthetic OCR'}]}).encode()) as ocr:
            await process_job(client,{1:object()},self.store,{'max_photo_bytes':1024,'ocr_binary':'/synthetic/ocr'},types.SimpleNamespace(analyze=analyze),job)
        self.assertEqual(ocr.call_count,1);self.assertIn('ATTACHED IMAGE OCR',seen[0]);r=json.loads((self.store.root/'results'/(job['job_key']+'.json')).read_text())['result'];self.assertFalse(r['review']['validation']['valid']);self.assertFalse(r['execution_allowed'])
