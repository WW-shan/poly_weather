"""Shared helpers: proxy-fetch via smart-search + tolerant JSON loading."""
import json, os, re, subprocess, time, hashlib

INVALID = re.compile(r'(?<!\\)\\(?![\\/"bfnrtu])')
CACHE = 'data/raw'
os.makedirs(CACHE, exist_ok=True)

def load_json(path):
    raw = open(path, encoding='utf-8').read()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return json.loads(INVALID.sub(r'\\\\', raw))

def fetch(url, out=None, tries=4, pause=2.0, force=False):
    """Fetch a URL through smart-search, cache to data/raw/<sha>.json. Returns parsed JSON."""
    if out is None:
        out = os.path.join(CACHE, hashlib.sha1(url.encode()).hexdigest()[:16] + '.json')
    if os.path.exists(out) and os.path.getsize(out) > 32 and not force:
        try: return load_json(out)
        except Exception: pass
    for i in range(tries):
        subprocess.run(['smart-search','fetch',url,'--format','content','--output',out],
                       capture_output=True, text=True)
        if os.path.exists(out) and os.path.getsize(out) > 32:
            try: return load_json(out)
            except Exception: pass
        time.sleep(pause * (i+1))
    return None

def fetch_text(url, out=None, tries=4, pause=2.0, force=False):
    if out is None:
        out = os.path.join(CACHE, hashlib.sha1(url.encode()).hexdigest()[:16] + '.txt')
    if os.path.exists(out) and os.path.getsize(out) > 32 and not force:
        return open(out, encoding='utf-8').read()
    for i in range(tries):
        subprocess.run(['smart-search','fetch',url,'--format','content','--output',out],
                       capture_output=True, text=True)
        if os.path.exists(out) and os.path.getsize(out) > 32:
            return open(out, encoding='utf-8').read()
        time.sleep(pause * (i+1))
    return None
