"""用解盾后的 profile 打开 zlib.pro，抓渲染内容 + 导出 cookie。"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PROFILE = os.path.abspath("preview/_cfuser")
PORT = 9336
TARGET = "https://zlib.pro/"

# 1) 关掉占用该 profile 的 chrome（cookie 已落盘，关掉才能用 CDP 挂载）
print("[1] 关闭占用 profile 的 chrome…")
ps = r"""
Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" | Where-Object {
  $_.CommandLine -and $_.CommandLine -like '*_cfuser*'
} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; $_.ProcessId }
"""
out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
print("    关闭的 PID:", out.stdout.split() or "无")
time.sleep(3)

# 2) 启动 headless 挂载同一 profile
print("[2] 启动 headless chrome 挂载 profile…")
proc = subprocess.Popen([
    CHROME, "--headless=new", "--disable-gpu", "--no-first-run",
    "--remote-debugging-port=" + str(PORT), "--remote-allow-origins=*",
    f"--user-data-dir={PROFILE}", "about:blank",
])

ws_url = None
for _ in range(40):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=2) as r:
            ws_url = json.loads(r.read())["webSocketDebuggerUrl"]
            break
    except Exception:
        time.sleep(0.5)
if not ws_url:
    print("    连不上 DevTools"); proc.terminate(); sys.exit(1)
print("    DevTools OK")

import websocket
ws = websocket.create_connection(ws_url, timeout=60)
_id = [0]

def cmd(method, params=None, session=None, tolerate=False):
    _id[0] += 1
    msg = {"id": _id[0], "method": method, "params": params or {}}
    if session:
        msg["sessionId"] = session
    ws.send(json.dumps(msg))
    while True:
        d = json.loads(ws.recv())
        if d.get("id") == _id[0]:
            if "error" in d:
                if tolerate:
                    return None
                raise RuntimeError(str(d["error"])[:300])
            return d.get("result", {})


def ev(expr, sid):
    """容错版 evaluate：上下文切换/页面跳转时返回 None 而不是炸。"""
    r = cmd("Runtime.evaluate", {"expression": expr, "returnByValue": True},
            sid, tolerate=True)
    if not r:
        return None
    res = r.get("result") or {}
    if res.get("subtype") == "error":
        return None
    return res.get("value")

t = cmd("Target.createTarget", {"url": "about:blank"})
sid = cmd("Target.attachToTarget", {"targetId": t["targetId"], "flatten": True})["sessionId"]
cmd("Page.enable", {}, sid)
cmd("Runtime.enable", {}, sid)
cmd("Network.enable", {}, sid)
cmd("Page.navigate", {"url": TARGET}, sid)

print("[3] 等待页面渲染…")
text = ""
for i in range(30):
    time.sleep(1.5)
    raw = ev("JSON.stringify({t:document.title,l:document.body?document.body.innerText.length:0})", sid)
    if not raw:
        if i % 3 == 0:
            print(f"    [{i*1.5:.0f}s] (上下文切换中)")
        continue
    v = json.loads(raw)
    if i % 3 == 0:
        print(f"    [{i*1.5:.0f}s] title={v['t'][:40]!r} len={v['l']}")
    if v["l"] > 200 and "just a moment" not in v["t"].lower():
        print("    页面就绪")
        break

text = ev("document.body?document.body.innerText:''", sid) or ""
print("=" * 60)
print("正文长度:", len(text))
print(text[:3000])

raw_links = ev("JSON.stringify([...document.querySelectorAll('a[href]')].map(a=>({h:a.href,t:(a.innerText||'').trim().slice(0,60)})))", sid)
try:
    links = json.loads(raw_links or "[]")
except Exception:
    links = []
print("=" * 60)
print("链接数:", len(links))
zlinks = [l for l in links if re.search(r"z-?lib|1lib|singlelogin|zlib\.", l["h"], re.I)]
for l in zlinks[:40]:
    print(f"  {l['h']}   [{l['t']}]")

# 4) 取 cookie
res = cmd("Network.getAllCookies", {}, sid, tolerate=True) or {}
cookies = res.get("cookies", [])
print("=" * 60)
print("cookie 总数:", len(cookies))
by_dom = {}
for c in cookies:
    d = c.get("domain", "")
    by_dom.setdefault(d, []).append(c["name"])
for d, names in sorted(by_dom.items()):
    print(f"  {d}: {', '.join(names)}")

os.makedirs("preview", exist_ok=True)
open("preview/zlibpro_page.txt", "w", encoding="utf-8").write(
    text + "\n\n--- Z-LINKS ---\n" + "\n".join(f"{l['h']}\t{l['t']}" for l in zlinks))

# 写 cookie 文件（只导 zlib 相关域）
zl = [c for c in cookies if re.search(r"z-?lib|1lib|singlelogin|zlib\.", c.get("domain", ""), re.I)]
lines = ["# Netscape HTTP Cookie File", ""]
for c in zl:
    d = c.get("domain", "")
    if not d.startswith("."):
        d = "." + d
    exp = c.get("expires")
    exp = int(exp) if isinstance(exp, (int, float)) and exp > 0 else 0
    lines.append("\t".join([d, "TRUE", c.get("path", "/") or "/",
                            "TRUE" if c.get("secure") else "FALSE", str(exp),
                            c["name"], c.get("value", "")]))
open("data/zlib-home/cookies-zlib.txt", "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
print(f"\n已写 data/zlib-home/cookies-zlib.txt（{len(zl)} 条）")
print("含 cf_clearance:", any(c["name"] == "cf_clearance" for c in zl))

ws.close()
proc.terminate()
