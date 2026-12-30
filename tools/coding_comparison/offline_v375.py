"""Local paired experience development. No generation or resume of benchmark work."""
import csv
import hashlib
import json
import os
import random
import sys
from collections import Counter
from pathlib import Path

HERE=Path(__file__).resolve()
sys.path.insert(0,str(HERE.parent))
from native_v370 import P,r
from lessons_v371 import PROMPT,compose

ART=r.CODE/'artifacts/local-v375'
V372=ART.parent/'local-v372'
def rows(p):
    with p.open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))

def prepare():
    ART.mkdir(exist_ok=True)
    pool=[]
    stats={}
    for name,audit,run,seed in [('G2',ART.parent/'local-v371/G2-audit','local-v371g2','37101'),('G3',V372/'G3-pause','local-v372g3','37201')]:
        src=rows(audit/('runs.csv' if name=='G2' else 'scores.csv'))
        paths=[r.DATA/'runs'/run/'generation'/('D0-'+seed)/x['task']for x in src if x['arm']=='D0' and x.get('seed',seed)==seed]
        assert len(paths)>=15
        pool+=sorted(paths,key=lambda p:hashlib.sha256(('v375/'+p.name).encode()).digest())[:15]
        windows=[x for x in rows(audit/'windows.csv')if x['arm'] not in ('S','D0')]
        shown=[x for x in windows if x.get('shown')or x.get('lessons')]
        stats[name]=dict(windows=len(windows),shown=len(shown),when_shown=Counter(x.get('action')or x.get('operation')for x in shown),with_later_check_in_window=sum(bool(x.get('check_events'))for x in shown) if name=='G3' else None)
    assert len(set(p.name for p in pool))==30
    compose(pool,ART/'packets')
    r.write(ART/'feedback.json',dict(base_prompt=PROMPT,previous_P9=(V372/'P9.txt').read_text(),development=stats,
        caution='Display and subsequent action do not establish adoption. Missing measurement is null. Same historical panels for prompt development and extraction, no independent transfer claims. Prioritize underrepresented supported situations (unreturned work, regression, setup blockers, applied unverified) over routine checkpoints, never invent them.'))
    (ART/'reflect.txt').write_text((V372/'reflection.txt').read_text()+' Revise the previous P9 with this application feedback. No input card list exists. Keep the six trigger names unchanged.')
    jobs=[]
    rng=random.Random(37501)
    for key in sorted(r.read(ART/'packets/index.json')):
        jobs.extend([[key,t]for t in rng.sample(['E0','E1'],2)])
    files=[HERE,HERE.with_name('lessons_v371.py'),ART/'reflect.txt',ART/'feedback.json',*list((ART/'packets').glob('*'))]
    return dict(jobs=jobs,seed=37501,max_tokens=16384,inputs={str(p.relative_to(r.CODE)):r.digest(p)for p in files})

def main(op,*args):
    assert os.getuid()
    os.umask(0o077)
    r.configure('v375h',HERE)
    P.ROOT=P.host.ROOT=r.DATA
    P.RUN=r.base.RUN
    ipc=r.DATA/'runs/q75h'
    P.entry=lambda:[str(HERE)]
    plan=ART/'paired.json'
    if op=='prepare':
        assert not plan.exists()
        r.write(plan,prepare())
        return
    p=r.read(plan)
    assert all(r.digest(r.CODE/k)==v for k,v in p['inputs'].items())
    if op=='launch':
        assert not P.WORK.exists()
        ipc.mkdir()
        (ipc/'local-v353').symlink_to(P.WORK,target_is_directory=True)
        P.WORK.mkdir(mode=0o700)
        (r.DATA/'runs'/P.LABEL).symlink_to(P.WORK,target_is_directory=True)
        print(P.host.unit_start(P.UNIT+'.service',['/usr/bin/python3',str(HERE),'queue'],550,22,18000))
    elif op=='queue':
        # A single live reflector. Release paired jobs only after the addendum is frozen.
        P.queue(dict(p,jobs=[['feedback','P9']]),decision_summary=lambda plan:None,admission=lambda slots:r.admit(slots)[:1],capacity_check=r.capacity,lifetime=2700,max_cards=1)
    elif op=='serve':
        P.resources.WORK=ipc/'local-v326r1'
        return r.serve('v353',*args,probe_timeout=60)
    else:
        key,tag,slot=args
        assert op=='generate' and ([key,tag] in p['jobs'] or (key,tag)==('feedback','P9'))
        d=P.WORK/'generation'/tag/key
        d.mkdir(parents=True)
        model=r.Local(P.WORK/f'runtime-Q-{slot}/inference.sock',d,131072,seed=p['seed'])
        if tag=='P9':
            prompt=(ART/'reflect.txt').read_text()
            user=(ART/'feedback.json').read_text()
        else:
            prompt=PROMPT
            if tag=='E1':prompt+='\n'+(ART/'E1.txt').read_text()
            user=(ART/'packets'/(key+'.json')).read_text()
        ans=model('gen',dict(messages=[dict(role='system',content=prompt),dict(role='user',content=user)],max_tokens=p['max_tokens']))
        x=ans['choices'][0]
        body=(x['message'].get('content')or '').strip()
        item=dict(request=ans['id'],usage=ans['usage'],finish=x['finish_reason'])
        if tag=='P9':
            item['addendum']=body
        else:
            try:item['card']=json.loads(body.removeprefix('```json').removesuffix('```').strip())
            except ValueError:item['card']=None
        r.write(d/'summary.json',item)
if __name__=='__main__':main(*sys.argv[1:])
