"""Fail publication checks without printing any matched personal/secret values."""
import argparse,ipaddress,re,subprocess
from pathlib import Path

RULES={
    'personal_home_path':r'/Users/[A-Za-z0-9._-]+/',
    'telegram_numeric_identifier':r'(?<!\d)-100\d{8,13}(?!\d)',
    'phone_number':r'(?<!\w)\+\d[\d ()-]{8,}\d',
    'email_address':r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b',
    'github_token':r'\bgh[pousr]_[A-Za-z0-9_]{20,}\b',
    'provider_token':r'\bsk-[A-Za-z0-9_-]{20,}\b',
    'private_key':r'-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----',
    'literal_api_hash':r'''(?i)api_hash["']?\s*[:=]\s*["'][a-f0-9]{32}["']''',
}


def scan_text(text):
    found=[name for name,pattern in RULES.items() if re.search(pattern,text)]
    for candidate in re.findall(r'(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])',text):
        try:
            address=ipaddress.ip_address(candidate)
            if not address.is_loopback and (address.is_private or (address.version==4 and address.packed[0]==100 and 64<=address.packed[1]<=127)):found.append('private_network_address')
        except ValueError:pass
    return sorted(set(found))


def scan_files(root,paths):
    failures=[]
    for name in paths:
        p=root/name
        if not p.is_file():continue
        private_name=p.name=='.env' or '.session' in p.name and not p.name.endswith('.py') or p.suffix in ['.db','.sqlite','.jsonl','.gguf','.pem','.key','.png','.jpg','.jpeg'] or p.name=='config.local.json'
        if p.suffix=='.json' and name not in ['docs/models.json','docs/config.example.json']:private_name=True
        if p.suffix=='.csv' and name!='docs/evaluation-summary.csv':private_name=True
        if private_name:failures.append((name,'private_data_or_binary_artifact'));continue
        try:text=p.read_text()
        except UnicodeError:failures.append((name,'unreviewed_binary'));continue
        for rule in scan_text(text):failures.append((name,rule))
    return failures


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',default='.');p.add_argument('--staged',action='store_true');a=p.parse_args();root=Path(a.root).resolve();args=['git','-C',str(root)]
    args+=['diff','--cached','--name-only','-z','--diff-filter=ACMR'] if a.staged else ['ls-files','-z']
    paths=subprocess.check_output(args).decode().split('\0');failures=scan_files(root,[x for x in paths if x])
    for path,rule in failures:print(path+': '+rule)
    print('Publication checks: '+str(len(failures))+' finding(s). Matched values are never printed.')
    return int(bool(failures))

if __name__=='__main__':raise SystemExit(main())
