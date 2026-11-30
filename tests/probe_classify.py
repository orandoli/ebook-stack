import os, sys, json
sys.path.insert(0, "zweb")
os.environ.setdefault("HOME", os.path.join(os.getcwd(), "tests", ".probehome"))
import app as za

TARGETS = ["https://zlib.pro", "https://z-lib.gd", "https://1lib.sk",
           "https://z-library.sk", "https://z-lib.fm", "not-a-real-domain-xyz123.com"]

for t in TARGETS:
    r = za.probe_domain(t)
    print(f"--- {t}")
    print(f"    判定: {r['verdict']}  ({r.get('label')})  ok={r['ok']}")
    print(f"    说明: {r.get('detail','')[:90]}")
    for c in r.get("checks", []):
        print(f"      [{c['step']}] status={c.get('status')} {c.get('verdict','')} {c.get('detail','')[:40]} {c.get('error','')[:50]}")
