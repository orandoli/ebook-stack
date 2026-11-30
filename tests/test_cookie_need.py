import io, json, sys, urllib.request
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
B = "http://127.0.0.1:8090"

print("=== 池里每个账号的认证方式 ===")
with urllib.request.urlopen(B + "/api/pool", timeout=180) as r:
    d = json.loads(r.read().decode())
for a in d.get("accounts") or []:
    pr = a.get("profile") or {}
    print(f"  {a['id']:<18} hasSession={str(a.get('hasSession')):<5} ok={str(a['ok']):<5} "
          f"剩={pr.get('daily_remaining')}  {pr.get('name','')}")

print()
print("=== 不带 cookie 直接打 EAPI（证明 cookie 是必需的）===")
st, body = None, ""
import ssl
ctx = ssl.create_default_context(); ctx.check_hostname=False; ctx.verify_mode=ssl.CERT_NONE
req = urllib.request.Request("https://86110101.xyz/eapi/user/profile",
                             headers={"User-Agent": "Go-http-client/2.0"})
try:
    with urllib.request.urlopen(req, timeout=20, context=ctx) as r:
        st, body = r.status, r.read(300).decode("utf-8", "replace")
except urllib.error.HTTPError as e:
    st, body = e.code, e.read(300).decode("utf-8", "replace")
print(f"  无 cookie: status={st}  body={body[:150]}")

print()
print("=== 带 cookie（从 session 取）===")
sess = json.load(open("data/zlib-home/accounts/86110101-xyz/.config/zlib/session.json", encoding="utf-8"))
ck = "; ".join(f"{k}={v}" for k, v in sess["cookies"].items())
req2 = urllib.request.Request("https://86110101.xyz/eapi/user/profile",
                              headers={"User-Agent": "Go-http-client/2.0", "Cookie": ck})
try:
    with urllib.request.urlopen(req2, timeout=20, context=ctx) as r:
        body2 = r.read(400).decode("utf-8", "replace")
    print(f"  有 cookie: status=200  body={body2[:200]}")
except Exception as e:
    print("  失败:", str(e)[:120])
