import io, json, sys, urllib.request
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

B = "http://127.0.0.1:8090"
def g(p, t=30):
    with urllib.request.urlopen(B + p, timeout=t) as r:
        return r.status, json.loads(r.read().decode())

print("=== 真网关 8090（容器内）===")
for path in ("/api/status", "/api/domains", "/api/accounts", "/api/harvest-state"):
    try:
        st, d = g(path, 60)
        print(f"\n{path} -> {st}")
        if path == "/api/status":
            print("  version:", d.get("version"), " pooled:", d.get("pool"))
        elif path == "/api/domains":
            print("  可用:", d.get("ok"))
            print("  检查:", len(d.get("checked") or []), "历史:", d.get("historyCount"))
        elif path == "/api/accounts":
            print("  账号库:", d.get("count"))
            for h, v in (d.get("hosts") or {}).items():
                print(f"    {h}: {v['count']} 个")
        else:
            s = d.get("state") or {}
            print("  running:", s.get("running"), "accounts:", s.get("accounts"),
                  "ok:", len(s.get("ok") or []))
    except Exception as e:
        print(f"\n{path} -> 失败 {type(e).__name__}: {str(e)[:120]}")

print()
print("=== 池 ===")
try:
    st, d = g("/api/pool", 120)
    for a in d.get("accounts") or []:
        pr = a.get("profile") or {}
        print(f"  {a['id']:<20} ok={a['ok']}  {a.get('domain','')[:35]}  额度={pr.get('downloadsToday')}/{pr.get('downloadLimit')}")
except Exception as e:
    print("  失败:", str(e)[:150])
