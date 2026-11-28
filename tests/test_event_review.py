import copy,unittest
from bot.event_review import review_events
from test_event_contract import event

class LiteralReviewTests(unittest.TestCase):
 def test_labelled_stop_fixed_without_mutating_raw(self):
  e=event();e.update(type='entry_plan',asset=None,entry_low=.3971,entry_high=.3971,targets=[.4512],stop_value=.3799,source_quote='#Tia Entry: .3971 SL: 0.3799 TP: .4512');b={'events':[e],'review_note':''};old=copy.deepcopy(b)
  r=review_events(b,'#Tia\n'+e['source_quote']);self.assertEqual(b,old);self.assertEqual(r['extraction']['events'][0]['asset'],'TIA');self.assertEqual(r['extraction']['events'][0]['stop_status'],'explicit');self.assertFalse(r['execution_allowed'])
 def test_multiple_hashtags_do_not_resolve_asset(self):
  e=event();e['asset']=None;r=review_events({'events':[e],'review_note':''},'#BTC #ETH '+e['source_quote']);self.assertIsNone(r['extraction']['events'][0]['asset'])
 def test_fabricated_stop_quote_not_repaired(self):
  e=event();e.update(stop_value=90,source_quote='SL: 90');r=review_events({'events':[e],'review_note':''},'SL: 95');self.assertEqual(r['changes'],[]);self.assertFalse(r['validation']['valid'])
 def test_single_caption_hashtag_supplies_review_only_management_label(self):
  e=event();e.update(type='stop_update',asset=None,entry_low=None,entry_high=None,targets=[],stop_status='entry_reference',source_quote='move stop to entry')
  r=review_events({'events':[e],'review_note':''},'#Tia move stop to entry');self.assertEqual(r['extraction']['events'][0]['asset'],'TIA');self.assertFalse(r['symbol_listing_verified']);self.assertFalse(r['execution_allowed'])
 def test_reply_only_entry_rejected(self):
  e=event();r=review_events({'events':[e],'review_note':''},'Move stop to entry',e['source_quote']);self.assertFalse(r['validation']['valid']);self.assertIn('0:event_not_grounded_in_current_caption',r['validation']['issues'])
 def test_move_stop_to_entry_keeps_reference_not_numeric(self):
  e=event();e.update(type='stop_update',entry_low=None,entry_high=None,targets=[],stop_value=68000,stop_status='explicit_no_stop',source_quote='Stop loss đã được đẩy về entry 68k.');r=review_events({'events':[e],'review_note':''},e['source_quote']);v=r['extraction']['events'][0];self.assertEqual(v['stop_status'],'entry_reference');self.assertIsNone(v['stop_value']);self.assertTrue(r['validation']['valid'])
