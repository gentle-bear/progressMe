from pathlib import Path
from getpass import getpass
import os,re,sys,tempfile
root=Path.cwd()
if not (root/'app/progressme_ai.py').is_file(): sys.exit('Run from EnglishLab root after install.py')
url=input('Gateway URL: ').strip(); key=getpass('Gateway Key: ').strip()
if not re.fullmatch(r'https://[a-z0-9]+\.supabase\.co/functions/v1/[a-zA-Z0-9_-]+',url) or not re.fullmatch(r'[0-9a-fA-F]{64}',key): sys.exit('Expected HTTPS Supabase function URL and 64 hex characters; no changes made')
p=root/'.env'; lines=p.read_text().splitlines() if p.exists() else []
lines=[l for l in lines if not re.match(r'^\s*(?:export\s+)?ENGLISHLAB_GATEWAY_(?:URL|KEY)\s*=',l)]
lines += ['ENGLISHLAB_GATEWAY_URL='+url,'ENGLISHLAB_GATEWAY_KEY='+key]
fd,name=tempfile.mkstemp(dir=root,prefix='.env.tmp.'); os.fchmod(fd,0o600)
with os.fdopen(fd,'w') as f: f.write('\n'.join(lines)+'\n')
os.replace(name,p)
print('Gateway configured; secrets not printed.')
