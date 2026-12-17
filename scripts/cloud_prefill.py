"""Estimate cloud prefill speed from recorded first-token times (rough; see research/notes-v1.1.md).

  uv run python scripts/cloud_prefill.py
"""
import json,glob
import numpy as np
rng=np.random.default_rng(0)
def lad(X,y):   # median regression by IRLS: queue spikes barely count
    b=np.linalg.lstsq(X,y,rcond=None)[0]
    for _ in range(60):
        w=1/np.sqrt(np.maximum(abs(y-X@b),1e-3)); b=np.linalg.lstsq(X*w[:,None],y*w,rcond=None)[0]
    return b
for m in('gemini-4-carbon','gemini-4-neon','gemini-4-hydrogen','gemini-3.5-flash-lite'):
    R=[]
    for f in sorted(glob.glob(f'results/raw/v1.0/{m}/*/*.json')):
        for c in json.load(open(f))['calls']:
            u=c.get('server_usage') or {}
            if c['http_status']==200 and u.get('total_tokens') and c.get('ttft_s'):
                p=u['prompt_tokens'];k=c.get('cached_tokens') or 0
                R.append((p-k,k,u['total_tokens']-p-u['completion_tokens'],c['ttft_s']))
    R=np.array(R,float); new,ca,th,t=R.T
    for name,x in(('uncached',new),('all input',new+ca)):
        cols=[np.ones(len(t)),x/1000]+([th/1000] if th.any() else [])
        X=np.stack(cols,1); b=lad(X,t); B=[]
        for _ in range(2000):
            i=rng.integers(0,len(t),len(t))
            if np.linalg.matrix_rank(X[i])==X.shape[1]: B.append(lad(X[i],t[i])[1])
        lo,med,hi=np.percentile(B,[2.5,50,97.5])
        print(m,name,'n',len(t),'new max',int(x.max()),'| base s',round(b[0],2),'| s per 1k',round(b[1],4),'95%',round(lo,4),round(hi,4),'| tok/s point',round(1000/b[1]) if b[1]>0 else 'inf','low end',round(1000/hi) if hi>0 else None,'high end',round(1000/lo) if lo>0 else 'unbounded')
    q=(new>=5000); e=new[q]/t[q]; print('   new>=5k: n',q.sum(),'new/ttft quartiles',np.percentile(e,[25,50,75]).round(),'max',e.max().round())
