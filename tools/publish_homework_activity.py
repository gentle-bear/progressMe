"""Publish an existing local homework status report into the read-only Docker bind mount."""
import json
import os
import shutil
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent

def publish():
    source=ROOT/'.private/progressme-homework-status.json'
    data=json.loads(source.read_text(encoding='utf-8'))
    key=data.get('classroom_key','')
    if not isinstance(key,str) or len(key)!=64 or any(c not in '0123456789abcdef' for c in key) or data.get('coverage')!='rendered_dom_only':
        raise ValueError('Invalid report')
    dest=ROOT/'.private/progressme-collector/activity'/f'{key}.json'
    dest.parent.mkdir(parents=True,exist_ok=True)
    temp=dest.with_suffix('.tmp')
    shutil.copy2(source,temp);os.chmod(temp,0o600);temp.replace(dest)
    print('Homework report published locally:',data.get('row_label_count'),'rows')

if __name__=='__main__': publish()
