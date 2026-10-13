import sys, os, time, subprocess
sys.path.insert(0,'scripts')
from pmfetch import load_fixed
U="0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d"
def fetch(url,out):
    for a in range(4):
        if os.path.exists(out) and os.path.getsize(out)>1000:
            try: load_fixed(out); return True
            except Exception: pass
        subprocess.run(['smart-search','fetch',url,'--format','content','--output',out],capture_output=True,text=True)
        if os.path.exists(out) and os.path.getsize(out)>1000:
            try: load_fixed(out); return True
            except Exception: pass
        time.sleep(3)
    return False
end=int(sys.argv[1]); pages=int(sys.argv[2])
for i in range(pages):
    p=f"data/win_{end}.json"
    url=f"https://data-api.polymarket.com/activity?user={U}&limit=500&end={end}"
    if not fetch(url,p):
        print(end,"FAILED",flush=True); break
    d=load_fixed(p)
    if not d:
        print(end,"EMPTY",flush=True); break
    oldest=d[-1]['timestamp']
    print(end,len(d),"->",oldest,flush=True)
    if oldest>=end: 
        print("no progress",flush=True); break
    end=oldest
