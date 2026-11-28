import unittest
from bot.event_semantics import semantic_review
class SemanticReviewTests(unittest.TestCase):
 def test_consolidation_is_not_buying_schedule(self):
  e={'type':'accumulation_plan','source_quote':'Đợi sw tích lũy rồi xem tiếp'};r=semantic_review({'events':[e]});self.assertFalse(r['semantic_checks_pass']);self.assertEqual(e['type'],'accumulation_plan');self.assertFalse(r['execution_allowed'])
 def test_explicit_purchase_and_negation(self):
  for quote,expected in [('Mỗi ngày mua 5% vốn trong vùng này',True),('Buy 5% daily',True),('không mua lúc này',False)]:
   self.assertEqual(semantic_review({'events':[{'type':'accumulation_plan','source_quote':quote}]})['semantic_checks_pass'],expected)
