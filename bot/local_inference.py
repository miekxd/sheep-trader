"""Local inference adapter. No provider fallback, tool calls or exchange imports."""
import json,time,urllib.parse,urllib.request,urllib.error
from pathlib import Path
from bot.staged_events import VERSION,DETECT_SYSTEM,DETECT_SCHEMA,FACT_SYSTEM,FACT_SCHEMA,numbered_lines,ground_detection,ground_facts,assemble,literal_review
from bot.event_semantics import semantic_review


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        raise urllib.error.HTTPError(req.full_url,code,'Local inference redirects are disabled',headers,fp)


class LocalInference:
    def __init__(self,base_url,model,key_file,timeout=65):
        parts=urllib.parse.urlparse(base_url)
        if parts.scheme not in ['http','https'] or parts.hostname not in ['localhost','127.0.0.1','::1'] or parts.username or parts.password or parts.query or parts.fragment:
            raise ValueError('A plain localhost model endpoint is required')
        if not 1<=timeout<=90:raise ValueError('Bounded timeout required')
        self.base=base_url.rstrip('/')+'/';self.model=model;self.key=Path(key_file).expanduser().read_text().strip();self.timeout=timeout;self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def health(self):
        url=self.base.rsplit('/v1/',1)[0]+'/health';req=urllib.request.Request(url,headers={'Authorization':'Bearer '+self.key})
        with self.opener.open(req,timeout=min(10,self.timeout)) as stream:
            if json.load(stream).get('status')!='ok':return False
        req=urllib.request.Request(self.base+'models',headers={'Authorization':'Bearer '+self.key})
        with self.opener.open(req,timeout=min(10,self.timeout)) as stream:
            if self.model not in [x.get('id') for x in json.load(stream).get('data',[])]:return False
        try:
            req=urllib.request.Request(url.rsplit('/health',1)[0]+'/slots',headers={'Authorization':'Bearer '+self.key})
            with self.opener.open(req,timeout=min(10,self.timeout)) as stream:return not any(x.get('is_processing') for x in json.load(stream))
        except urllib.error.HTTPError as error:
            if error.code==404:return True
            raise
    def analyze(self,caption):
        stages={};started=time.monotonic()
        def request(name,system,schema,payload,tokens):
            body={'model':self.model,'messages':[{'role':'system','content':system},{'role':'user','content':json.dumps(payload,ensure_ascii=False)}],'max_tokens':tokens,'temperature':0,'seed':42,'cache_prompt':True,'chat_template_kwargs':{'enable_thinking':False},'response_format':{'type':'json_schema','json_schema':{'name':'review_events','strict':True,'schema':schema}}}
            req=urllib.request.Request(self.base+'chat/completions',data=json.dumps(body).encode(),headers={'Authorization':'Bearer '+self.key,'Content-Type':'application/json'});t=time.monotonic()
            with self.opener.open(req,timeout=self.timeout) as stream:answer=json.load(stream)
            choice=answer['choices'][0];stages[name]={'raw_content':choice['message']['content'],'wall_s':time.monotonic()-t,'finish_reason':choice.get('finish_reason'),'usage':answer.get('usage'),'timings':answer.get('timings')}
            if choice.get('finish_reason')!='stop':raise RuntimeError('Incomplete model response')
            return json.loads(choice['message']['content'])
        detection=request('detection',DETECT_SYSTEM,DETECT_SCHEMA,{'caption_lines':numbered_lines(caption)},850);grounded=ground_detection(detection,caption);facts={'facts':[]}
        if grounded['events']:
            try:
                raw=request('facts',FACT_SYSTEM,FACT_SCHEMA,{'caption_lines':numbered_lines(caption),'detected_events':[dict(event_index=i,**event) for i,event in enumerate(grounded['events'])]},1500);facts=ground_facts(raw,caption)
            except Exception as error:stages['fact_failure']={'error_type':type(error).__name__}
        reviewed=literal_review(assemble(grounded,facts,caption),caption)
        if 'fact_failure' in stages:reviewed['validation']['issues'].append('fact_stage_failed_detection_retained');reviewed['validation']['valid']=False
        return {'version':VERSION,'raw_stages':stages,'grounded_detection':grounded,'review':reviewed,'semantic_review':semantic_review(reviewed['extraction']),'wall_s':time.monotonic()-started,'human_review_required':True,'execution_allowed':False}
