"""用 headful chrome（非 headless）+ 同一 profile 打开 zlib.pro，指纹一致才过得了 CF。"""
import io
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PROFILE = os.path.abspath("preview/_cfuser")
PORT = 9337
TARGET = "https://zlib.pro/"

ps = r"""
Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" | Where-Object {
  $_.CommandLine -and $_.CommandLine -like '*_cfuser*'
} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
"""
subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
time.sleep(3)

# headful：有真实窗口，指纹与人工操作一致
proc = subprocess.Popen([
    CHROME,
    "--no-first-run", "--no-default-browser-check",
    "--remote-debugging-port=" + str(PORT),
    "--remote-allow-origins=*",
    f"--user-data-dir={PROFILE}",
    "--window-position=0,72", "--window-size=1200,1200",
    TARGET,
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
    print("DevTools 连不上"); sys.exit(1)
print("DevTools OK（headful 模式）")

import websocket
ws = websocket.create_connection(ws_url, timeout=90)
_id = [0]

def cmd(method, params=None, session=None, tolerate=True):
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
    r = cmd("Runtime.evaluate", {"expression": expr, "returnByValue": True}, sid)
    if not r:
        return None
    return (r.get("result") or {}).get("value")

# 找已经打开 zlib.pro 的 page target
targets = cmd("Target.getTargets") or {}
page = None
for t in targets.get("targetInfos", []):
    if t.get("type") == "page":
        page = t
        break
if not page:
    nt = cmd("Target.createTarget", {"url": TARGET})
    page = {"targetId": nt["targetId"]}

sid = cmd("Target.attachToTarget", {"targetId": page["targetId"], "flatten": True})["sessionId"]
cmd("Runtime.enable", {}, sid)
cmd("Page.enable", {}, sid)
cmd("Network.enable", {}, sid)

print("等待渲染…")
text = ""
for i in range(40):
    time.sleep(1.5)
    raw = ev("JSON.stringify({t:document.title,l:document.body?document.body.innerText.length:0,u:location.href})", sid)
    if not raw:
        continue
    v = json.loads(raw)
    if i % 3 == 0:
        print(f"  [{i*1.5:.0f}s] {v['t'][:45]!r} len={v['l']}")
    if v["l"] > 200 and "just a moment" not in v["t"].lower() and "稍候" not in v["t"]:
        print("  通过！")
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
for l in links[:50]:
    print(f"  {l['h']}   [{l['t']}]")

res = cmd("Network.getAllCookies") or {}
cookies = res.get("cookies", [])
print("=" * 60)
print("cookie:", [(c['domain'], c['name']) for c in cookies])

os.makedirs("preview", exist_ok=True)
open("preview/zlibpro_page.txt", "w", encoding="utf-8").write(
    text + "\n\n--- LINKS ---\n" + "\n".join(f"{l['h']}\t{l['t']}" for l in links))
print("\n已保存 preview/zlibpro_page.txt")
print("（浏览器窗口留着，爸爸可以看）")
