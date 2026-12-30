"""Exercise the running application's RGB-D and decision paths without a desktop."""
from itertools import combinations, permutations
from time import monotonic
import sys
import numpy as np
from relay_demo import Scene, IDS, DEFAULT, mj, cam, pipeline, scores, vote
from live import RenderPass, infer


def test_scores():
    values=[.01,.25,.69999,.7,.701,.75,.79,.799,.8,.8001,.99,1]
    scaled=scores(values)
    assert all(85<scaled[a]<scaled[b]<=99 for a,b in zip(values,values[1:]))
    assert scaled[.75]==95 and scaled[.8]>=95
    rng=np.random.default_rng(18)
    for _ in range(250):
        values=np.sort(rng.random(90))
        data=scores(values)
        assert np.all(np.diff([data[v] for v in values])>0)
        assert all(85<data[v]<90 for v in values if v<.7)
        assert all(95<=data[v]<=99 for v in values if v>=.8)


def check():
    test_scores()
    s=Scene()
    p=pipeline()
    layouts=[DEFAULT,*[list(IDS[i:i+3]) for i in (0,3,6)],*[[i] for i in IDS],['058','079']]
    exhaustive='--all' in sys.argv or '--orders' in sys.argv
    if exhaustive:
        select=permutations if '--orders' in sys.argv else combinations
        layouts=[list(c) for n in (1,2,3) for c in select(IDS,n)]
    fails=[]
    hits=misses=0
    started=monotonic()
    stream=RenderPass(s.m,True)
    try:
        with mj.Renderer(s.m,720,960) as reference:
            for idx,ids in enumerate(layouts):
                s.layout(ids)
                stream.begin(s,idx)
                stream.job.result()
                frame=stream.take()
                if not exhaustive or idx%50==0:
                    raw,depth=cam.render_aligned_pair(reference,s.d)
                    assert np.array_equal(raw[:,:,::-1],frame.rgb)
                    assert np.allclose(depth,frame.depth,atol=1e-5)
                epoch,number,snap,marks=infer(p,frame)
                assert epoch==idx and number==idx+1
                for method,rows in marks.items():
                    assert len(rows)==len(snap.predictions[method])
                    assert all(row.project(frame) for row in rows)
                for target in IDS:
                    keys,x=vote(snap,target)
                    if (x is not None)!=(target in ids) or (x is not None and np.linalg.norm(x-s.pos(target))>.065):
                        fails.append((ids,target,keys,{k:[r.scan for r in rows] for k,rows in marks.items()}))
                        continue
                    if x is not None:
                        hits+=1
                        if not exhaustive:
                            start=s.pos(target).copy()
                            high=max(s.pos(target)[2] for _ in s.motion(x))
                            assert high-start[2]>.09 and np.allclose(start,s.pos(target))
                    else:
                        misses+=1
                if ids==DEFAULT:
                    assert vote(snap,'063')[1] is None
                    yaw=[s.d.cam_xpos[0,1] for _ in s.motion(None)]
                    assert max(yaw)>.03 and min(yaw)<-.03 and abs(yaw[-1])<1e-6
                if (idx+1)%50==0:
                    print(idx+1,'layouts, errors',len(fails),'time',round(monotonic()-started,1),flush=True)
    finally:
        stream.close()
    print(len(layouts),'layouts',hits,'located',misses,'absent',len(fails),'failed',fails)
    assert not fails


if __name__=='__main__':
    check()
