import unittest
from bot.staged_events import assemble
class StagedTests(unittest.TestCase):
 def test_missing_prices_do_not_erase_event(self):
  d={'events':[{'type':'entry_plan','asset':'ETH','direction':'long','status':'planned','source_quote':'#ETH long future; prices in image'}]};r=assemble(d,{'facts':[]},d['events'][0]['source_quote']);self.assertEqual(len(r['extraction']['events']),1);self.assertIsNone(r['extraction']['events'][0]['entry_low']);self.assertFalse(r['execution_allowed'])
 def test_background_is_retained(self):
  r=assemble({'events':[],'background':'education','background_quote':'Manage risk.'},{'facts':[]},'Manage risk.');self.assertEqual(r['extraction']['events'][0]['type'],'education');self.assertTrue(r['validation']['valid'])
 def test_fact_index_and_quote_fail_closed(self):
  d={'events':[{'type':'entry_plan','asset':'BTC','direction':'long','status':'planned','source_quote':'BTC long'}]};r=assemble(d,{'facts':[{'event_index':99}]},'BTC long');self.assertFalse(r['validation']['valid'])
 def test_fabricated_detector_quote_not_hidden_by_fact_quote(self):
  d={'events':[{'type':'stop_update','asset':'BTC','direction':None,'status':'reported','source_quote':'fabricated'}]};r=assemble(d,{'facts':[{'event_index':0,'quotes':['BTC stop to entry']}]},'BTC stop to entry');self.assertFalse(r['validation']['valid'])

class GroundingTests(unittest.TestCase):
 def test_line_ids_map_to_original_source(self):
  from bot.staged_events import line_quote
  caption='first\n\n  SL 90\nlast'
  self.assertEqual(line_quote([2],caption),'SL 90')
  self.assertEqual(line_quote([1,3],caption),caption)
 def test_invalid_line_ids_rejected(self):
  from bot.staged_events import line_quote
  for ids in [[],[0],[99],[True],['1']]:
   with self.assertRaises(ValueError):line_quote(ids,'hello')
 def test_literal_stop_correction_and_instrument_abstention(self):
  from bot.staged_events import assemble,literal_review
  d={'events':[{'type':'entry_plan','asset':'GOLD','direction':'long','status':'planned','source_quote':'Gold long. Entry 100 SL 90 TP 120'}]}
  f={'facts':[{'event_index':0,'market':'commodity','instrument':'spot','entry_low':100,'entry_high':100,'stop_value':90,'stop_status':'absent_in_source','targets':[120],'quotes':['Entry 100 SL 90 TP 120']}]}
  r=literal_review(assemble(d,f,d['events'][0]['source_quote']),d['events'][0]['source_quote']);self.assertEqual(r['extraction']['events'][0]['stop_status'],'explicit');self.assertEqual(r['extraction']['events'][0]['instrument'],'unknown');self.assertTrue(r['validation']['valid']);self.assertFalse(r['execution_allowed'])
