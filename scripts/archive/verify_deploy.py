import io, json, sys, time, urllib.request, urllib.error
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

B = "http://127.0.0.1:8090"

def req(path, data=None, method=None, t=90):
    r = urllib.request.Request(B + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={"Content-Type": "application/json"} if data is not None else {},
        method=method)
    try:
        with urllib.request.urlopen(r, timeout=t) as resp:
            return resp.status, dict(resp.headers), resp.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode()

print("=== 上线验证 ===")
for p in ("/", "/healthz"):
    st, hd, body = req(p)
    cc = hd.get("Cache-Control") or hd.get("cache-control")
    print(f"  {p:<10} HTTP {st}  Cache-Control={cc}  len={len(body)}")

print()
print("=== /api/domains 时间戳 ===")
st, _, body = req("/api/domains")
d = json.loads(body)
print("  finishedAt:", d.get("finishedAt"))
print("  可用:", len(d.get("ok") or []), " 检查:", len(d.get("checked") or []))
for c in (d.get("checked") or [])[:4]:
    print(f"    {c['domain']:<42} {c.get('verdict'):<12} checkedAt={c.get('checkedAt')}")

print()
print("=== quick-add（真实域名，带 provision）===")
st, _, body = req("/api/pool/quick-add", {"domain": "article.sk", "tryProvision": True}, t=180)
print("  HTTP", st)
print(" ", body[:400])
