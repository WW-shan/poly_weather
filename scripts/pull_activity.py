import sys, os, time, subprocess
sys.path.insert(0,'scripts')
from pmfetch import load_fixed
base="https://data-api.polymarket.com/activity?user=0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d&limit=500&offset="
def fetch(url,out):
    for a in range(5):
        if os.path.exists(out) and os.path.getsize(out)>1000:
            try:
                load_fixed(out); return True
            except Exception: pass
        subprocess.run(['smart-search','fetch',url,'--format','content','--output',out],capture_output=True,text=True)
        if os.path.exists(out) and os.path.getsize(out)>1000:
            try: load_fixed(out); return True
            except Exception: pass
        time.sleep(3)
    return False
off=int(sys.argv[1]) if len(sys.argv)>1 else 2500
while off<=40000:
    p=f"data/activity_{off}.json"
    ok=fetch(base+str(off),p)
    if not ok:
        print(off,"FAILED",flush=True); break
    d=load_fixed(p)
    print(off,len(d),d[0]['timestamp'],d[-1]['timestamp'],flush=True)
    if len(d)<500: break
    off+=500
