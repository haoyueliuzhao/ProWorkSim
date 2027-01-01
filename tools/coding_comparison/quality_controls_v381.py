"""Use only task images with independent static review. Mirror access follows the V2 adapter."""
from concurrent.futures import ThreadPoolExecutor,as_completed
import os,shutil
from inputs_v381 import ART, CACHE, read, fixed, r
from controls_v381 import verify,pro

def main():
    assert os.getuid()
    os.umask(0o077)
    initial=read(CACHE/'assertion-review.json')
    fixed(ART/'assertion-review.json',initial)
    cat=read(ART.parent/'local-v376/catalog.json')['rows']
    rows=read(ART/'shortlist.json')
    targets=[k for k,v in initial.items() if v['alignment']=='consistent']
    failures={};jobs={}
    with ThreadPoolExecutor(2)as pool:
        for key in targets:
            t=rows[key]
            if (ART/f'control-{key}.json').exists():continue
            if shutil.disk_usage(r.DATA).free<150*1024**3:
                failures[key]='low_space';continue
            i=cat[t['row']]['iid']
            try:
                pro.image(i)
            except Exception as exc:
                failures[key]=dict(kind=type(exc).__name__,reason=str(getattr(exc,'stderr',b''))[-220:])
                print(key,failures[key],flush=True)
                continue
            jobs[pool.submit(verify,(key,t))]=key
        for f in as_completed(jobs):
            try:f.result()
            except Exception as exc:
                failures[jobs[f]]=type(exc).__name__
    fixed(ART/'environment.json',dict(screened=targets,errors=failures))
if __name__=='__main__':main()
