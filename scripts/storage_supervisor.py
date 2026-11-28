"""Internal-disk launcher: wait for verified storage before loading external code."""
import argparse,json,os,plistlib,subprocess,tempfile,time
from pathlib import Path


def main():
    os.umask(0o077);p=argparse.ArgumentParser(description=__doc__);p.add_argument('--config',required=True);p.add_argument('--app-dir',required=True);p.add_argument('--python',required=True);p.add_argument('--packages');a=p.parse_args();config=Path(a.config).expanduser()
    if config.stat().st_mode&0o077:raise ValueError('Private configuration required')
    cfg=json.loads(config.read_text());root=Path(cfg['volume_root']);expected=cfg.get('volume_uuid')
    while True:
        try:
            if not root.is_dir():raise RuntimeError('Storage absent')
            info=plistlib.loads(subprocess.check_output(['/usr/sbin/diskutil','info','-plist',str(root)],stderr=subprocess.PIPE,timeout=10))
            if Path(str(info.get('MountPoint',''))).resolve()!=root.resolve() or expected and str(info.get('VolumeUUID','')).casefold()!=expected.casefold():raise RuntimeError('Storage identity mismatch')
            if not Path(a.app_dir).is_dir() or not Path(a.python).is_file():raise RuntimeError('Application not ready')
            os.chdir(a.app_dir);os.environ['PYTHONPATH']=str(Path(a.app_dir).resolve())+(os.pathsep+str(Path(a.packages).resolve()) if a.packages else '');os.environ['PYTHONUNBUFFERED']='1';os.environ['PYTHONDONTWRITEBYTECODE']='1';os.execv(a.python,[a.python,'-m','scripts.run_review_service','--config',str(config)])
        except Exception as error:
            # No source data, URLs, credentials or account identifiers in status/logs.
            target=Path(cfg['health_file']);target.parent.mkdir(parents=True,exist_ok=True,mode=0o700);fd,name=tempfile.mkstemp(dir=target.parent,prefix='.health-')
            with os.fdopen(fd,'w') as stream:json.dump({'status':'storage_or_application_unavailable','updated_at':time.time(),'error_type':type(error).__name__,'execution_allowed':False},stream)
            os.replace(name,target);time.sleep(60)

if __name__=='__main__':
    try:main()
    except Exception as error:print(json.dumps({'event':'supervisor_stopped','error_type':type(error).__name__}),flush=True);raise SystemExit(1)
