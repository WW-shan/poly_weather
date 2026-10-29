import sys, os, json
sys.path.insert(0,'scripts')
from pmlib import atomic_write_json, fetch

BASE="https://gamma-api.polymarket.com/events"
def collect(tag='weather', closed='false', out_path=None):
    out=[]; seen=set(); off=0
    complete=False
    out_path = out_path or f'data/raw/events_{tag}.json'
    while off<=2000:
        url=f"{BASE}?tag_slug={tag}&closed={closed}&limit=100&offset={off}&order=volume24hr&ascending=false"
        d=fetch(url, out=f"data/raw/ev_{tag}_{closed}_{off}.json", force=True)
        if d is None:
            raise RuntimeError(f'event page fetch failed at offset {off}')
        if not isinstance(d, list):
            raise RuntimeError(
                f'event page returned {type(d).__name__} at offset {off}')
        new=0
        for e in d:
            if e['slug'] not in seen: seen.add(e['slug']); out.append(e); new+=1
        print(off, "got", len(d), "new", new, flush=True)
        if len(d)<100 or new==0:
            complete=True
            break
        off+=100
    if not complete:
        raise RuntimeError('event pagination exceeded the 2,100-event window')
    atomic_write_json(out_path, out)
    print("TOTAL events:",len(out))
    return out

if __name__=='__main__':
    collect()
