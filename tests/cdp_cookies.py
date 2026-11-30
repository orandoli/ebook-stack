"""通过 CDP 的 Network.getAllCookies 拿明文 cookie，写成 Netscape 格式。"""
import json
import sys

import websocket

ws_url, domain, out_path = sys.argv[1], sys.argv[2], sys.argv[3]

ws = websocket.create_connection(ws_url, timeout=30)
_id = [0]


def cmd(method, params=None, session=None):
    _id[0] += 1
    msg = {"id": _id[0], "method": method, "params": params or {}}
    if session:
        msg["sessionId"] = session
    ws.send(json.dumps(msg))
    while True:
        data = json.loads(ws.recv())
        if data.get("id") == _id[0]:
            if "error" in data:
                raise RuntimeError(str(data["error"])[:300])
            return data.get("result", {})


t = cmd("Target.createTarget", {"url": "about:blank"})
sid = cmd("Target.attachToTarget", {"targetId": t["targetId"], "flatten": True})["sessionId"]
cmd("Network.enable", {}, sid)

res = cmd("Network.getAllCookies", {}, sid)
cookies = res.get("cookies", [])
print(f"CDP 返回 {len(cookies)} 个 cookie")

dom = domain.lower().lstrip(".")
matched = []
for c in cookies:
    d = (c.get("domain") or "").lower().lstrip(".")
    if d == dom or d.endswith("." + dom) or dom.endswith("." + d):
        matched.append(c)

print(f"匹配 {dom} 的 cookie: {len(matched)} 个")
for c in matched:
    print(f"  {c['name']} (domain={c['domain']}, path={c.get('path')}, "
          f"expires={c.get('expires')}, secure={c.get('secure')}, httpOnly={c.get('httpOnly')})")

if not matched:
    print("没匹配到，可能盾还没过或没访问过该站")
    ws.close()
    sys.exit(2)

names = {c["name"] for c in matched}
for must in ("cf_clearance",):
    print(f"包含 {must}: {must in names}")

lines = ["# Netscape HTTP Cookie File", "# exported by zweb export-cookies.ps1", ""]
for c in matched:
    d = c.get("domain", "")
    if not d.startswith("."):
        d = "." + d
    include_sub = "TRUE"
    path = c.get("path", "/") or "/"
    secure = "TRUE" if c.get("secure") else "FALSE"
    exp = c.get("expires")
    exp = int(exp) if isinstance(exp, (int, float)) and exp > 0 else 0
    lines.append("\t".join([d, include_sub, path, secure, str(exp), c["name"], c.get("value", "")]))

with open(out_path, "w", encoding="utf-8", newline="\n") as f:
    f.write("\n".join(lines) + "\n")

print(f"已写入 {out_path}（{len(matched)} 条）")
ws.close()
