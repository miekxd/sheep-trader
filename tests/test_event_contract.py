import unittest
from bot.event_extractor import props,validate_events


def event():
    value={key:None for key in props};value.update(type='conditional_entry',asset='BTC',market='crypto',instrument='unknown',direction='short',status='conditional',entry_low=79000,entry_high=84000,targets=[50000,45000],stop_status='absent_in_source',source_quote='Short if price reaches 79k–84k. Targets 50k and 45k.')
    return value

class EventContractTests(unittest.TestCase):
    def test_range_is_preserved_and_never_executes(self):
        result=validate_events({'events':[event()],'review_note':''},event()['source_quote'])
        self.assertTrue(result['valid']);self.assertFalse(result['execution_allowed'])
    def test_malformed_and_unverified_numbers_fail_closed(self):
        for field,value in [('targets',None),('entry_low',True),('stop_status','invented')]:
            row=event();row[field]=value
            self.assertFalse(validate_events({'events':[row],'review_note':''},row['source_quote'])['valid'])
        row=event();row['targets']=[12345]
        self.assertIn('0:unverified_numeric_target',validate_events({'events':[row],'review_note':''},row['source_quote'])['issues'])
    def test_stop_semantics_and_instrument_must_have_support(self):
        for field,value,issue in [('instrument','perpetual','unsupported_perpetual'),('stop_status','explicit_no_stop','unsupported_no_stop')]:
            row=event();row[field]=value
            self.assertIn('0:'+issue,validate_events({'events':[row],'review_note':''},row['source_quote'])['issues'])
    def test_computed_allocation_is_not_source_evidence(self):
        row=event();row.update(type='accumulation_plan',allocation_percent=1.25)
        self.assertIn('0:unverified_allocation_percent',validate_events({'events':[row],'review_note':''},row['source_quote'])['issues'])
    def test_management_cannot_reopen_position(self):
        value=event();value['type']='stop_update';result=validate_events({'events':[value],'review_note':''},value['source_quote'])
        self.assertIn('0:management_event_has_new_entry',result['issues'])
    def test_reversed_range_and_fabricated_quote_rejected(self):
        value=event();value['entry_low']=90000;result=validate_events({'events':[value],'review_note':''},'Different post')
        self.assertIn('0:reversed_range',result['issues']);self.assertIn('0:unverified_quote',result['issues'])

if __name__=='__main__':unittest.main()
