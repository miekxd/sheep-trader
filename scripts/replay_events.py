"""Replay saved research events into review-only plan links, entirely offline."""
import argparse,json,os,csv
from pathlib import Path
from bot.shadow_positions import replay

def main():
 os.umask(0o077);p=argparse.ArgumentParser(description=__doc__);p.add_argument('--input',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);p.add_argument('--max-age-days',type=int,default=30);args=p.parse_args()
 if not 1<=args.max_age_days<=365:raise SystemExit('max-age-days must be 1–365')
 records=[json.loads(x) for x in args.input.read_text().splitlines() if x.strip()];result=replay(records,args.max_age_days)
 args.output_dir.mkdir(parents=True,exist_ok=False);(args.output_dir/'links.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
 fields=['channel_id','message_id','event_index','event_type','asset','status','resolution_reason','linked_plan_id','human_review_required','execution_allowed']
 with (args.output_dir/'review-queue.csv').open('w') as f:
  w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(result['observations'])
 print(json.dumps({'observations':len(result['observations']),'duplicates_ignored':result['duplicates_ignored'],'conflicts':len(result['conflicting_revisions']),'execution_allowed':False,'output':str(args.output_dir)}))

if __name__=='__main__':main()
