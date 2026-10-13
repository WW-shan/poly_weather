import json, re, subprocess, sys, time, os

INVALID = re.compile(r'\\(?![\\/"bfnrtu])')

def load_fixed(path):
    raw = open(path, encoding='utf-8').read()
    raw = INVALID.sub(r'\\\\', raw)
    return json.loads(raw)

def fetch(url, out):
    if os.path.exists(out) and os.path.getsize(out) > 10:
        return
    for attempt in range(3):
        r = subprocess.run(['smart-search','fetch',url,'--format','content','--output',out],
                           capture_output=True, text=True)
        if os.path.exists(out) and os.path.getsize(out) > 10:
            return
        time.sleep(2)
    raise SystemExit('fetch failed: '+url)

if __name__ == '__main__':
    d = load_fixed(sys.argv[1])
    print(len(d))
