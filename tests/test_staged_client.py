import io,json,tempfile,types,unittest,urllib.error
from pathlib import Path
from unittest.mock import patch
from scripts.analyze_events import analyze

class StagedClientTests(unittest.TestCase):
 def config(self,url='http://127.0.0.1:18435/v1'):
  return types.SimpleNamespace(MODEL_BASE_URL=url,MODEL_API_KEY='test-placeholder',MODEL_NAME='test')
 def test_fact_network_failure_retains_detection_for_review(self):
  d={'events':[{'type':'entry_plan','asset':'BTC','direction':'long','status':'planned','line_ids':[1,2]}],'background':'analysis','background_line_ids':[1]}
  response={'choices':[{'finish_reason':'stop','message':{'content':json.dumps(d)}}]}
  with tempfile.TemporaryDirectory() as folder:
   p=Path(folder)/'messages.jsonl';p.write_text(json.dumps({'channel_id':1,'message_id':2,'date':'2026-11-01T00:00:00+00:00','text':'#BTC long now\nEntry 100'})+'\n')
   with patch.dict('sys.modules',{'bot.config':self.config()}),patch('scripts.analyze_events.subprocess.check_output',return_value='1'),patch('scripts.analyze_events.urllib.request.urlopen',side_effect=[io.BytesIO(json.dumps(response).encode()),urllib.error.URLError('offline')]):
    r=analyze(folder,1,2)
   self.assertEqual(len(r['review']['extraction']['events']),1);self.assertFalse(r['review']['validation']['valid']);self.assertIn('fact_failure',r['raw_stages']);self.assertFalse(r['execution_allowed'])
 def test_remote_provider_is_rejected_before_network(self):
  with patch.dict('sys.modules',{'bot.config':self.config('https://example.com/v1')}),patch('scripts.analyze_events.urllib.request.urlopen') as net:
   with self.assertRaises(ValueError):analyze('/missing',1,2)
   net.assert_not_called()
