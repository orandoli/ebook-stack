import io, json, sys, urllib.request
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

B = "http://127.0.0.1:8090"
def post(p, d, t=120):
    req = urllib.request.Request(B + p, data=json.dumps(d).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=t) as r:
        return json.loads(r.read().decode())

print("=== 池状态 ===")
with urllib.request.urlopen(B + "/api/pool", timeout=90) as r:
    p = json.loads(r.read().decode())
for a in p.get("accounts") or []:
    pr = a.get("profile") or {}
    print(f"  {a['id']:<20} ok={a['ok']}  额度={pr.get('daily_amount')}/{pr.get('daily_allowed')}  {pr.get('name','')}")

print()
print("=== 真实搜索：三体 ===")
s = post("/api/search", {"query": "三体", "count": 5, "ext": ["epub"]})
print("  ok:", s.get("ok"), " account:", s.get("account"), " 条数:", len(s.get("results") or []))
for b in (s.get("results") or [])[:5]:
    ttl = (b.get("title") or "")[:40]
    print(f"    {b.get('id')}  {ttl}  [{b.get('extension')}]")

print()
print("=== 真实搜索：人类简史 ===")
s2 = post("/api/search", {"query": "人类简史", "count": 3})
print("  ok:", s2.get("ok"), " 条数:", len(s2.get("results") or []))
for b in (s2.get("results") or [])[:3]:
    print(f"    {b.get('id')}  {(b.get('title') or '')[:45]}")
