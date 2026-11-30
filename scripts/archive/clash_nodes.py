import io, os, json, sys, urllib.request
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

API = "http://127.0.0.1:9097"
SECRET = os.environ["EBOOK_DEBUG_CLASH_SECRET"]

def get(p, t=10):
    req = urllib.request.Request(API + p, headers={"Authorization": "Bearer " + SECRET})
    with urllib.request.urlopen(req, timeout=t) as r:
        return json.loads(r.read().decode())

try:
    v = get("/version")
    print("controller OK:", v)
except Exception as e:
    print("连不上:", str(e)[:150])
    sys.exit(1)

proxies = get("/proxies").get("proxies", {})
print("代理条目数:", len(proxies))

# 找选择器（selector）和当前选择
selectors = {k: v for k, v in proxies.items() if v.get("type") in ("Selector", "URLTest", "Fallback", "LoadBalance")}
print("\n选择器:")
for name, v in list(selectors.items())[:10]:
    print(f"  {name}  type={v['type']}  now={v.get('now')}  候选={len(v.get('all') or [])}")

# 列出真实节点
real = [k for k, v in proxies.items() if v.get("type") in ("Shadowsocks", "Vmess", "Trojan", "Hysteria2", "Vless", "SS", "WireGuard")]
print(f"\n真实节点 {len(real)} 个，前 10:")
for n in real[:10]:
    print("   ", n)
