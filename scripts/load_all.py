"""Load every activity/trade record captured for the target wallet, de-duplicated."""
import sys, os, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pmlib import load_json

def load_all(patterns=('data/activity_*.json','data/win_*.json','data/tr_*.json','data/trades_probe.json')):
    recs = {}
    for pat in patterns:
        for p in glob.glob(pat):
            try: d = load_json(p)
            except Exception: continue
            if not isinstance(d, list): continue
            for r in d:
                k = (r.get('transactionHash'), r.get('timestamp'), r.get('type'),
                     r.get('asset'), r.get('size'))
                if 'type' not in r and 'side' in r:
                    r = dict(r); r['type'] = 'TRADE'
                recs[k] = r
    out = list(recs.values())
    out.sort(key=lambda r: r['timestamp'], reverse=True)
    return out

if __name__ == '__main__':
    import datetime, collections
    d = load_all()
    f = lambda t: datetime.datetime.utcfromtimestamp(t).strftime('%Y-%m-%d %H:%M UTC')
    print(f"records: {len(d)}")
    if d:
        print(f"range  : {f(d[-1]['timestamp'])}  ->  {f(d[0]['timestamp'])}")
        print(dict(collections.Counter(r['type'] for r in d)))
