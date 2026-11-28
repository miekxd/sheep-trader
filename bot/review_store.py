"""Private immutable evidence and durable, review-only job queue."""
import hashlib,json,os,sqlite3,tempfile,time
from pathlib import Path


def canonical(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()


def atomic_json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    descriptor,name=tempfile.mkstemp(prefix='.write-',dir=path.parent)
    try:
        with os.fdopen(descriptor,'wb') as stream:
            stream.write(canonical(value));stream.flush();os.fsync(stream.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)


class ReviewStore:
    def __init__(self,root,fingerprint):
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        for part in ['raw','images','ocr','results']:(self.root/part).mkdir(exist_ok=True,mode=0o700)
        self.fingerprint=fingerprint;self.db=sqlite3.connect(self.root/'review.sqlite');self.db.execute('pragma journal_mode=WAL');self.db.execute('pragma busy_timeout=5000')
        self.db.executescript('''
        create table if not exists sources(revision text primary key,channel_id integer not null,message_id integer not null,raw_path text not null,captured_at real not null);
        create table if not exists jobs(job_key text primary key,revision text not null,pipeline text not null,status text not null,attempts integer not null default 0,next_attempt real not null default 0,error_type text,created_at real not null,unique(revision,pipeline));
        create table if not exists checkpoints(channel_id integer primary key,last_id integer not null);
        create index if not exists queue_ready on jobs(status,next_attempt,created_at);
        create index if not exists source_identity on sources(channel_id,message_id);
        ''');self.db.commit();os.chmod(self.root/'review.sqlite',0o600)
    def ingest(self,source,enqueue=True):
        revision=hashlib.sha256(canonical(source)).hexdigest();raw=self.root/'raw'/(revision+'.json')
        if not raw.exists():atomic_json(raw,{'source_sha256':revision,'source':source,'captured_at':time.time()})
        existed=self.db.execute('select 1 from sources where revision=?',(revision,)).fetchone() is not None
        key=hashlib.sha256((revision+self.fingerprint).encode()).hexdigest()
        with self.db:
            self.db.execute('insert or ignore into sources values(?,?,?,?,?)',(revision,source['channel_id'],source['message_id'],str(raw),time.time()))
            if enqueue and not existed:self.db.execute('insert or ignore into jobs(job_key,revision,pipeline,status,created_at) values(?,?,?,?,?)',(key,revision,self.fingerprint,'pending',time.time()))
        return key,revision
    def checkpoint(self,channel):
        row=self.db.execute('select last_id from checkpoints where channel_id=?',(channel,)).fetchone();return row[0] if row else None
    def advance(self,channel,message):
        with self.db:self.db.execute('insert into checkpoints values(?,?) on conflict(channel_id) do update set last_id=max(last_id,excluded.last_id)',(channel,message))
    def recover(self,max_attempts=3):
        with self.db:
            self.db.execute("update jobs set status='needs_reprocess' where pipeline!=? and status in ('pending','running')",(self.fingerprint,))
            self.db.execute("update jobs set status=case when attempts>=? then 'failed' else 'pending' end where status='running'",(max_attempts,))
    def lease(self):
        self.db.execute('begin immediate')
        try:
            row=self.db.execute("select job_key,revision,attempts from jobs where status='pending' and pipeline=? and next_attempt<=? order by created_at limit 1",(self.fingerprint,time.time())).fetchone()
            if row:self.db.execute("update jobs set status='running',attempts=attempts+1 where job_key=?",(row[0],))
            self.db.commit()
        except BaseException:self.db.rollback();raise
        if not row:return None
        try:
            source=json.loads((self.root/'raw'/(row[1]+'.json')).read_text())['source']
            if hashlib.sha256(canonical(source)).hexdigest()!=row[1]:raise ValueError('Source integrity mismatch')
        except Exception:
            with self.db:self.db.execute("update jobs set status='failed',error_type='EvidenceIntegrityError' where job_key=?",(row[0],))
            raise ValueError('Source evidence integrity failure') from None
        return {'job_key':row[0],'revision':row[1],'attempts':row[2]+1,'source':source}
    def complete(self,job,result):
        # A completed model call is never a human approval or verified fill.
        artifact={'job_key':job['job_key'],'source_sha256':job['revision'],'pipeline':self.fingerprint,'result':result,'human_review_required':True,'execution_allowed':False}
        atomic_json(self.root/'results'/(job['job_key']+'.json'),artifact)
        with self.db:self.db.execute("update jobs set status='needs_review',error_type=null where job_key=?",(job['job_key'],))
    def fail(self,job,error_type,max_attempts=3):
        status='failed' if job['attempts']>=max_attempts else 'pending'
        with self.db:self.db.execute('update jobs set status=?,next_attempt=?,error_type=? where job_key=?',(status,time.time()+min(300,30*2**job['attempts']),error_type,job['job_key']))
    def counts(self):
        return {'sources':self.db.execute('select count(*) from sources').fetchone()[0],'jobs':dict(self.db.execute('select status,count(*) from jobs group by status').fetchall())}
    def retry_failed(self,limit=10):
        with self.db:self.db.execute("update jobs set status='pending',attempts=0,next_attempt=0 where job_key in (select job_key from jobs where status='failed' order by created_at limit ?)",(limit,))
    def close(self):self.db.close()
