"""Build the static dashboard from actual reports; history is not written back to Git."""
from __future__ import annotations
import argparse
import json
import shutil
from pathlib import Path
from datetime import datetime
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT=Path(__file__).resolve().parent
PUBLIC_HISTORY='https://gsasr.github.io/continuous-quality-pipeline/history.json'
MAX=2*1024*1024
KEEP=16

def valid(run):
    if not isinstance(run,dict) or run.get('schema_version')!=1 or run.get('source')!='live':
        return False
    try:
        stamp=datetime.fromisoformat(run['ran_at'].replace('Z','+00:00'))
    except (AttributeError,ValueError,KeyError):
        return False
    return stamp.tzinfo is not None and isinstance(run.get('projects'),list) and isinstance(run.get('regressions'),list)

def load_history(path):
    if not path.exists(): return []
    data=json.loads(path.read_text())
    if not isinstance(data,dict) or not isinstance(data.get('runs'),list):
        raise ValueError(f'invalid history: {path.name}')
    if not all(valid(x) for x in data['runs']):
        raise ValueError(f'stale or non-observational history: {path.name}')
    return data['runs']

def sort_runs(runs):
    uniq={r['ran_at']:r for r in runs}
    return sorted(uniq.values(),key=lambda r:datetime.fromisoformat(r['ran_at'].replace('Z','+00:00')),reverse=True)[:KEEP]

def jsonfile(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def prepare(base:Path, previous:Path, *, remote=False):
    history=load_history(ROOT/'bootstrap.json')
    if remote:
        try:
            req=Request(PUBLIC_HISTORY,headers={'User-Agent':'Applied AI Portfolio quality pipeline','Cache-Control':'no-cache'})
            with urlopen(req,timeout=15) as res:
                if res.geturl()!=PUBLIC_HISTORY: raise ValueError('unexpected history redirect')
                raw=res.read(MAX+1)
                if len(raw)>MAX: raise ValueError('history size limit')
                data=json.loads(raw)
                if not isinstance(data,dict) or not isinstance(data.get('runs'),list) or not all(valid(r) for r in data['runs']):
                    raise ValueError('published history does not match schema')
                history+=data['runs']
        except HTTPError as e:
            if e.code!=404: raise
    history=sort_runs(history)
    jsonfile(base,{'runs':history})
    if history:
        jsonfile(previous,history[0])

def assemble(base:Path, latest:Path, out:Path):
    history=load_history(base)
    run=json.loads(latest.read_text(encoding='utf-8'))
    if not valid(run): raise ValueError('latest report is not an actual run')
    if history and all(p.get('status') in ('unavailable','not_run') for p in run['projects']):
        # Preserve real observation of a bad runner, not as an outage or regression.
        run['run_note']='No project produced a confirmed result on this runner; inspect individual checks.'
    history=sort_runs(history+[run])
    out.mkdir(parents=True,exist_ok=True)
    for s in ('index.html','catalog.json'):
        shutil.copyfile(ROOT/s,out/s)
    jsonfile(out/'latest.json',history[0])
    jsonfile(out/'history.json',{'runs':history})
    (out/'.nojekyll').touch()

if __name__=='__main__':
    root=argparse.ArgumentParser()
    commands=root.add_subparsers(dest='command',required=True)
    p=commands.add_parser('prepare')
    p.add_argument('--base',type=Path,default=Path('base.json'))
    p.add_argument('--previous',type=Path,default=Path('previous.json'))
    p.add_argument('--remote',action='store_true')
    p=commands.add_parser('assemble')
    p.add_argument('--base',type=Path,default=Path('base.json'))
    p.add_argument('--latest',type=Path,default=Path('latest.json'))
    p.add_argument('--out',type=Path,default=Path('dist'))
    a=root.parse_args()
    if a.command=='prepare': prepare(a.base,a.previous,remote=a.remote)
    else: assemble(a.base,a.latest,a.out)
