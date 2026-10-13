import sys, os, json
sys.path.insert(0,'scripts')
from pmlib import fetch

BASE="https://gamma-api.polymarket.com/events"
def collect(tag='weather', closed='false'):
    out=[]; seen=set(); off=0
    while off<=2000:
        url=f"{BASE}?tag_slug={tag}&closed={closed}&limit=100&offset={off}&order=volume24hr&ascending=false"
        d=fetch(url, out=f"data/raw/ev_{tag}_{closed}_{off}.json")
        if not d: print("fail at",off); break
        new=0
        for e in d:
            if e['slug'] not in seen: seen.add(e['slug']); out.append(e); new+=1
        print(off, "got", len(d), "new", new, flush=True)
        if len(d)<100 or new==0: break
        off+=100
    json.dump(out, open(f'data/raw/events_{tag}.json','w'), ensure_ascii=False)
    print("TOTAL events:",len(out))
    return out

if __name__=='__main__':
    collect()
