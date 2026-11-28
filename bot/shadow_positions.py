"""Deterministic research-plan linkage. No portfolio, exchange or execution integration.

A linked plan is not a filled position. Replay recomputes all links from immutable
revisions; edits/deletions can invalidate earlier links without altering evidence.
"""
import datetime as dt
import hashlib
import json
import re
from bot.event_extractor import validate_events

PLANS = {'entry_plan', 'conditional_entry', 'accumulation_plan'}
MANAGEMENT = {'stop_update', 'partial_close', 'close_report', 'hold_update'}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def moment(value):
    parsed=dt.datetime.fromisoformat(value.replace('Z','+00:00'))
    if parsed.tzinfo is None: raise ValueError('Timezone required')
    return parsed


def symbol(value):
    # Deliberately do not equate XAUT/XAU, spot/perpetual, or infer quote pairs.
    return value.strip().upper() if isinstance(value,str) else None


def reference_numbers(text):
    values=[]
    for match in re.finditer(r'(?<![\w.])(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?:\s*[kK])?(?!\w)',text or ''):
        token=match.group().strip().lower().replace(',','')
        values.append(float(token[:-1].strip())*1000 if token.endswith('k') else float(token))
    return values


def replay(records, max_age_days=30):
    """Records require channel/message IDs, date, revision_at, source_text, bundle.

    Input may arrive out of order or be duplicated. Same-revision conflicting
    extractions fail closed. An intentionally chosen extraction belongs in its
    own dataset/run, rather than silently replacing another prediction.
    """
    groups={};seen=set();duplicates=0
    for record in records:
        h=digest(record)
        if h in seen:duplicates+=1;continue
        seen.add(h)
        key=(record['channel_id'],record['message_id']);moment(record['date']);moment(record['revision_at'])
        groups.setdefault(key,[]).append(record)
    latest={};conflicts=[]
    for key,versions in groups.items():
        stamp=max(moment(x['revision_at']) for x in versions);current=[x for x in versions if moment(x['revision_at'])==stamp]
        if len(current)!=1:conflicts.append(key);continue
        latest[key]=current[0]
    observations=[];plans={};post_roots={}
    ordered=sorted(latest.items(),key=lambda x:(max(moment(x[1]['date']),moment(x[1]['revision_at'])),x[0]))
    for key,record in ordered:
        if record.get('deleted'):continue
        validation=validate_events(record['bundle'],record['source_text'])
        caption=record.get('current_caption',record['source_text'])
        if validation['valid']:
            for index,event in enumerate(record['bundle'].get('events',[])):
                quote=event.get('source_quote','') if isinstance(event,dict) else ''
                if not isinstance(quote,str) or not quote or re.sub(r'\s+',' ',quote).casefold() not in re.sub(r'\s+',' ',caption).casefold():
                    validation['issues'].append(str(index)+':event_not_grounded_in_current_caption')
        validation['valid']=not validation['issues']
        if not validation['valid']:
            observations.append({'channel_id':key[0],'message_id':key[1],'status':'invalid_extraction','issues':validation['issues'],'human_review_required':True,'execution_allowed':False});continue
        roots=set()
        for index,event in enumerate(record['bundle']['events']):
            identity={'channel':key[0],'message':key[1],'revision':record['revision_at'],'event_index':index,'event':event}
            eid=digest(identity)
            row={'channel_id':key[0],'message_id':key[1],'event_index':index,'event_id':eid,'event_type':event['type'],'asset':event['asset'],'status':'non_position_event','candidate_plan_ids':[],'linked_plan_id':None,'human_review_required':True,'execution_allowed':False}
            if event['type'] in PLANS:
                row['status']='observed_unfilled_plan'
                if symbol(event['asset']) and event['entry_low'] is not None and event['entry_high'] is not None:
                    plans[eid]={'event':event,'record':record,'id':eid};roots.add(eid)
                else:row['status']='incomplete_plan'
            elif event['type'] in MANAGEMENT:
                reply=record.get('reply_to_message_id');ref=reference_numbers(event.get('position_reference'));pool=[];reason='no_explicit_anchor'
                if reply is not None:
                    reason='reply_unresolved';pool=[plans[x] for x in post_roots.get((key[0],reply),set()) if x in plans]
                elif ref:
                    reason='reference_unresolved';pool=[v for v in plans.values() if v['record']['channel_id']==key[0]]
                compatible=[]
                for plan in pool:
                    pe=plan['event'];pr=plan['record']
                    if not symbol(event['asset']) or symbol(event['asset'])!=symbol(pe['asset']):continue
                    if event['direction'] is not None and pe['direction'] is not None and event['direction']!=pe['direction']:continue
                    if event['instrument']!='unknown' and pe['instrument']!='unknown' and event['instrument']!=pe['instrument']:continue
                    if event['market']!='unknown' and pe['market']!='unknown' and event['market']!=pe['market']:continue
                    observed=max(moment(record['date']),moment(record['revision_at']))
                    available=max(moment(pr['date']),moment(pr['revision_at']))
                    age=(observed-available).total_seconds()/86400
                    if age<0 or age>max_age_days:continue
                    if ref and not any(pe['entry_low']<=n<=pe['entry_high'] for n in ref):continue
                    compatible.append(plan['id'])
                row['resolution_reason']=reason
                if reply is not None and not pool:
                    parent=latest.get((key[0],reply))
                    if (key[0],reply) in conflicts:row['resolution_reason']='parent_revision_conflict'
                    elif parent is None:row['resolution_reason']='parent_not_in_dataset'
                    elif parent.get('deleted'):row['resolution_reason']='parent_deleted'
                    elif max(moment(parent['date']),moment(parent['revision_at']))>max(moment(record['date']),moment(record['revision_at'])):
                        row['resolution_reason']='parent_revision_newer_than_update'
                    else:row['resolution_reason']='parent_invalid_or_incomplete'
                row['candidate_plan_ids']=sorted(compatible)
                if len(compatible)==1:
                    row['status']='linked_plan_review';row['resolution_reason']='unique_explicit_plan_anchor';row['linked_plan_id']=compatible[0];roots.add(compatible[0])
                elif len(compatible)>1:row['status']='ambiguous_plan_reference'
                else:row['status']=reason
            observations.append(row)
        post_roots[key]=roots
    return {'schema':'research-plan-links-v1','observations':observations,'duplicates_ignored':duplicates,'conflicting_revisions':[list(x) for x in sorted(conflicts)],'deleted_posts':sum(bool(x.get('deleted')) for x in latest.values()),'max_age_days':max_age_days,'position_fills_verified':False,'human_review_required':True,'execution_allowed':False}
