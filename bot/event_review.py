"""Auditable literal-evidence enrichment; raw model output remains immutable."""
import copy
import math
import re
from bot.event_extractor import validate_events

REVIEW_VERSION='literal-review-v2'


def review_events(bundle, caption, reply=''):
    reviewed=copy.deepcopy(bundle);changes=[]
    if not isinstance(reviewed,dict) or not isinstance(reviewed.get('events'),list):
        return {'extraction':reviewed,'changes':changes,'validation':validate_events(reviewed,caption+'\n'+reply),'execution_allowed':False,'human_review_required':True}
    hashtags=set(re.findall(r'(?<!\w)#([A-Za-z][A-Za-z0-9]{1,15})\b',caption))
    for index,event in enumerate(reviewed['events']):
        if not isinstance(event,dict):continue
        def setfield(field,value,rule,evidence):
            old=event.get(field)
            if old!=value:
                changes.append({'event_index':index,'field':field,'before':old,'after':value,'rule':rule,'literal_evidence':evidence});event[field]=value
        if event.get('type')=='entry_plan' and event.get('status')=='conditional':
            setfield('type','conditional_entry','preserve_model_conditional_status',event.get('source_quote',''))
        quote=event.get('source_quote','')
        if not isinstance(quote,str):continue
        is_verbatim=re.sub(r'\s+',' ',quote).casefold() in re.sub(r'\s+',' ',caption+'\n'+reply).casefold()
        if not is_verbatim or not quote:continue
        # Resolve a source label only when the same event quote contains it.
        if event.get('asset') is None and len(hashtags)==1:
            tag=next(iter(hashtags))
            if re.search(r'#'+re.escape(tag)+r'\b',quote,re.I) or event.get('type') in ['stop_update','partial_close','close_report','hold_update']:
                setfield('asset',tag.upper(),'single_caption_hashtag_management_context' if event.get('type') in ['stop_update','partial_close','close_report','hold_update'] else 'unique_caption_hashtag','#'+tag)
        ref=re.search(r'(?:stop(?:\s+loss)?|sl).{0,45}(?:về\s+entry|to\s+(?:the\s+)?entry)',quote,re.I)
        if event.get('type')=='stop_update' and ref:
            setfield('stop_status','entry_reference','literal_stop_to_entry',ref.group());setfield('stop_value',None,'literal_stop_to_entry',ref.group())
        else:
            match=re.search(r'(?<!\w)(?:sl|stop(?:\s+loss)?|cắt lỗ)\s*[:=]\s*(\d+(?:\.\d+)?)\b',quote,re.I)
            value=event.get('stop_value')
            if match and type(value) in (int,float) and math.isfinite(value) and math.isclose(float(match.group(1)),value,rel_tol=1e-9):
                setfield('stop_status','explicit','literal_labelled_stop',match.group())
    validation=validate_events(reviewed,caption+'\n'+reply)
    for index,event in enumerate(reviewed['events']):
        if not isinstance(event,dict):continue
        if event.get('type') in ['entry_plan','conditional_entry','accumulation_plan','stop_update','partial_close','close_report','hold_update']:
            quote=event.get('source_quote','')
            if not isinstance(quote,str) or not quote or re.sub(r'\s+',' ',quote).casefold() not in re.sub(r'\s+',' ',caption).casefold():
                validation['issues'].append(str(index)+':event_not_grounded_in_current_caption')
    validation['valid']=not validation['issues']
    return {'version':REVIEW_VERSION,'extraction':reviewed,'changes':changes,'validation':validation,'symbol_listing_verified':False,'human_review_required':True,'execution_allowed':False}
