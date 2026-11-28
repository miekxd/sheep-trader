"""Conservative semantic review flags. Never authorize an action or erase an event."""
import re
VERSION='semantic-review-v1'


def semantic_review(bundle):
    flags=[]
    for i,event in enumerate(bundle.get('events',[])):
        if event.get('type')!='accumulation_plan':continue
        quote=event.get('source_quote','')
        purchase=re.search(r'\b(?:mua|gom|buy(?:ing)?|purchase|dca)\b',quote,re.I)
        negated=re.search(r"\b(?:không|chưa|đừng|not|don't)\s+(?:nên\s+)?(?:mua|buy|gom|dca)\b",quote,re.I)
        if not purchase or negated:
            flags.append({'event_index':i,'issue':'accumulation_without_unambiguous_purchase_evidence','source_quote':quote})
    return {'version':VERSION,'semantic_checks_pass':not flags,'flags':flags,'human_review_required':True,'execution_allowed':False}
