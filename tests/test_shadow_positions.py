import copy,unittest
from bot.event_extractor import props
from bot.shadow_positions import replay

def event(kind='entry_plan',asset='BTC',entry=100):
 x={k:None for k in props};x.update(type=kind,asset=asset,market='crypto',instrument='unknown',direction='long',status='planned',entry_low=entry,entry_high=entry,targets=[],stop_status='absent_in_source',source_quote=f'{asset} entry {entry}')
 if kind not in ['entry_plan','conditional_entry','accumulation_plan']:x.update(entry_low=None,entry_high=None,status='reported',source_quote=f'{asset} stop to entry',stop_status='entry_reference',position_reference='entry')
 return x

def post(mid=1,kind='entry_plan',channel=1,reply=None,date='2026-11-01T00:00:00+00:00',events=None):
 es=events or [event(kind)];return {'channel_id':channel,'message_id':mid,'date':date,'revision_at':date,'reply_to_message_id':reply,'source_text':'\n'.join(e['source_quote'] for e in es),'bundle':{'events':es,'review_note':''}}

def status(result,mid):return [x for x in result['observations'] if x['message_id']==mid][-1]['status']

class ReplayTests(unittest.TestCase):
 def setUp(self):self.p=post();self.u=post(2,'stop_update',reply=1,date='2026-11-02T00:00:00+00:00')
 def test_reply_links_plan_without_claiming_fill(self):
  r=replay([self.p,self.u]);self.assertEqual(status(r,2),'linked_plan_review');self.assertFalse(r['position_fills_verified']);self.assertTrue(all(not x['execution_allowed'] for x in r['observations']))
 def test_duplicate_and_arrival_order_are_idempotent(self):
  a=replay([self.p,self.u]);b=replay([self.u,self.p,self.u]);self.assertEqual(a['observations'],b['observations']);self.assertEqual(b['duplicates_ignored'],1)
 def test_cross_channel_reply_cannot_link(self):
  self.u['channel_id']=2;self.assertEqual(status(replay([self.p,self.u]),2),'reply_unresolved')
 def test_asset_only_is_not_an_anchor(self):
  self.u['reply_to_message_id']=None;self.assertEqual(status(replay([self.p,self.u]),2),'no_explicit_anchor')
 def test_ambiguous_reply_is_not_guessed(self):
  self.p=post(events=[event(entry=100),event(entry=105)]);self.assertEqual(status(replay([self.p,self.u]),2),'ambiguous_plan_reference')
 def test_explicit_price_reference_disambiguates(self):
  self.p=post(events=[event(entry=100),event(entry=105)]);self.u['bundle']['events'][0]['position_reference']='entry 105';self.u['source_text']+=' entry 105';self.assertEqual(status(replay([self.p,self.u]),2),'linked_plan_review')
 def test_wrong_asset_instrument_direction_and_stale_are_blocked(self):
  for field,value in [('asset','ETH'),('direction','short')]:
   u=copy.deepcopy(self.u);u['bundle']['events'][0][field]=value;self.assertEqual(status(replay([self.p,u]),2),'reply_unresolved')
  self.u['date']=self.u['revision_at']='2026-12-15T00:00:00+00:00';self.assertEqual(status(replay([self.p,self.u]),2),'reply_unresolved')
 def test_instrument_conflict_and_gold_token_identity(self):
  self.p['bundle']['events'][0]['instrument']='spot';self.p['source_text']+=' spot'
  self.u['bundle']['events'][0]['instrument']='perpetual';self.u['source_text']+=' perpetual'
  self.assertEqual(status(replay([self.p,self.u]),2),'reply_unresolved')
  self.p=post(events=[event(asset='XAUT')]);self.u['bundle']['events'][0]['instrument']='unknown';self.u['bundle']['events'][0]['asset']='XAU'
  self.assertEqual(status(replay([self.p,self.u]),2),'reply_unresolved')
 def test_edit_and_delete_invalidate_links(self):
  edit=copy.deepcopy(self.p);edit['revision_at']='2026-11-03T00:00:00+00:00';edit['bundle']['events'][0]['asset']='ETH';self.assertEqual(status(replay([self.p,self.u,edit]),2),'reply_unresolved')
  deletion=copy.deepcopy(self.p);deletion.update(deleted=True,revision_at='2026-11-03T00:00:00+00:00');r=replay([self.p,self.u,deletion]);self.assertEqual(status(r,2),'reply_unresolved');self.assertEqual(r['deleted_posts'],1)
 def test_same_revision_conflict_quarantined(self):
  other=copy.deepcopy(self.p);other['bundle']['review_note']='different';r=replay([self.p,other,self.u]);self.assertEqual(r['conflicting_revisions'],[[1,1]]);self.assertEqual(status(r,2),'reply_unresolved')
 def test_update_chain_resolves_to_original_plan(self):
  u2=post(3,'partial_close',reply=2,date='2026-11-03T00:00:00+00:00');r=replay([self.p,self.u,u2]);self.assertEqual(status(r,3),'linked_plan_review');rows={x['message_id']:x for x in r['observations']};self.assertEqual(rows[2]['linked_plan_id'],rows[3]['linked_plan_id'])
 def test_future_plan_not_used(self):
  self.p['date']=self.p['revision_at']='2026-11-04T00:00:00+00:00';self.assertEqual(status(replay([self.p,self.u]),2),'reply_unresolved')
 def test_old_reply_plan_cannot_become_current_plan(self):
  self.p['current_caption']='Move stop to entry';r=replay([self.p,self.u]);self.assertEqual(status(r,1),'invalid_extraction');self.assertEqual(status(r,2),'reply_unresolved')
 def test_malformed_bundle_is_quarantined_without_crashing_replay(self):
  for bundle in [None,{'events':None,'review_note':''},{'events':[None],'review_note':''}]:
   p=copy.deepcopy(self.p);p['bundle']=bundle;r=replay([p,self.u]);self.assertEqual(status(r,1),'invalid_extraction');self.assertEqual(status(r,2),'reply_unresolved')
 def test_bad_extraction_never_seeds_links(self):
  self.p['bundle']['events'][0]['source_quote']='fabricated';r=replay([self.p,self.u]);self.assertEqual(status(r,1),'invalid_extraction');self.assertEqual(status(r,2),'reply_unresolved')

if __name__=='__main__':unittest.main()
