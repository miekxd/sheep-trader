"""Start, inspect or run one bounded cycle of the read-only review worker."""
import argparse,asyncio,json,os
from pathlib import Path
from bot.review_service import load_config,run,log,health


def main():
    os.umask(0o077);parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--config',required=True);parser.add_argument('--once',action='store_true');parser.add_argument('--status',action='store_true');args=parser.parse_args()
    try:
        cfg=load_config(args.config)
        if args.status:
            path=Path(cfg['health_file']);print(path.read_text() if path.exists() else json.dumps({'status':'not_started','execution_allowed':False}));return 0
        health(cfg,'starting')
        asyncio.run(run(cfg,once=args.once));return 0
    except KeyboardInterrupt:return 0
    except Exception as error:log('worker_stopped',error_type=type(error).__name__);return 1

if __name__=='__main__':raise SystemExit(main())
