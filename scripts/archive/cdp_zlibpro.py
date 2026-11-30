"""用 CDP 驱动真 Chrome 访问 zlib.pro，等 CF 盾过、等 JS 渲染完，取渲染后的文本与链接。"""
import json
import subprocess
import time
import urllib.request
import os
import re

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PROFILE = os.path.abspath("preview/_cdp")
PORT = 9333

os.makedirs(PROFILE, exist_ok=True)
proc = subprocess.Popen([
    CHROME,
    "--headless=new", "--disable-gpu", "--no-first-run",
    "--remote-debugging-port=" + str(PORT),
    "--remote-allow-origins=*",
    f"--user-data-dir={PROFILE}",
    "about:blank",
])

def cdp_ws_url():
    for _ in range(30):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=2) as r:
                return json.loads(r.read())["webSocketDebuggerUrl"]
        except Exception:
            time.sleep(0.5)
    return None

ws_url = cdp_ws_url()
print("devtools:", "ok" if ws_url else "FAIL")

# 用 websocket-client 驱动
try:
    import websocket
except ImportError:
    print("need websocket-client; installing…")
    subprocess.run(["E:\\ProgramData\\anaconda3\\python.exe", "-m", "pip", "install", "-q", "websocket-client"])
    import websocket

ws = websocket.create_connection(ws_url, timeout=60)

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
            return data

# 建一个 page target
t = cmd("Target.createTarget", {"url": "about:blank"})
tid = t["result"]["targetId"]
att = cmd("Target.attachToTarget", {"targetId": tid, "flatten": True})
sid = att["result"]["sessionId"]

cmd("Page.enable", {}, sid)
cmd("Runtime.enable", {}, sid)
cmd("Page.navigate", {"url": "https://zlib.pro/"}, sid)

# 轮询直到标题不是 "Just a moment" 且正文有内容
for i in range(40):
    time.sleep(1.5)
    r = cmd("Runtime.evaluate", {
        "expression": "JSON.stringify({t:document.title, l:document.body?document.body.innerText.length:0})",
        "returnByValue": True
    }, sid)
    try:
        val = json.loads(r["result"]["result"]["value"])
    except Exception:
        continue
    if i % 4 == 0:
        print(f"  [{i*1.5:.0f}s] title={val['t'][:40]!r} len={val['l']}")
    if val["l"] > 300 and "just a moment" not in val["t"].lower():
        print("  页面就绪")
        break

r = cmd("Runtime.evaluate", {
    "expression": "document.body ? document.body.innerText : ''",
    "returnByValue": True
}, sid)
text = r["result"]["result"].get("value", "")
print("=" * 60)
print("正文长度:", len(text))
print(text[:2500])

r2 = cmd("Runtime.evaluate", {
    "expression": "JSON.stringify([...document.querySelectorAll('a[href]')].map(a=>a.href))",
    "returnByValue": True
}, sid)
links = json.loads(r2["result"]["result"].get("value", "[]"))
print("=" * 60)
print("链接数:", len(links))
for l in links[:40]:
    print("  ", l)

open("tests/.probehome/zlibpro_rendered.txt", "w", encoding="utf-8").write(text + "\n\n---LINKS---\n" + "\n".join(links))

ws.close()
proc.terminate()
