"""继续抓 zlib.pro 的 quick.php（快捷入口）和 account.php（共享账号）。"""
import io
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PROFILE = os.path.abspath("preview/_cfuser")
PORT = 9338

ps = r"""
Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" | Where-Object {
  $_.CommandLine -and $_.CommandLine -like '*_cfuser*'
} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
"""
subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
time.sleep(3)

proc = subprocess.Popen([
    CHROME, "--no-first-run", "--no-default-browser-check",
    "--remote-debugging-port=" + str(PORT), "--remote-allow-origins=*",
    f"--user-data-dir={PROFILE}",
    "--window-position=0,72", "--window-size=1200,1200",
    "https://zlib.pro/",
])

ws_url = None
for _ in range(40):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=2) as r:
            ws_url = json.loads(r.read())["webSocketDebuggerUrl"]
            break
    except Exception:
        time.sleep(0.5)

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
                return None if tolerate else (_ for _ in ()).throw(RuntimeError(str(d["error"])))
            return d.get("result", {})

def ev(expr, sid):
    r = cmd("Runtime.evaluate", {"expression": expr, "returnByValue": True}, sid)
    return (r.get("result") or {}).get("value") if r else None

targets = cmd("Target.getTargets") or {}
page = next(t for t in targets.get("targetInfos", []) if t.get("type") == "page")
sid = cmd("Target.attachToTarget", {"targetId": page["targetId"], "flatten": True})["sessionId"]
cmd("Runtime.enable", {}, sid)
cmd("Page.enable", {}, sid)
cmd("Network.enable", {}, sid)

def visit(url, wait=3.0, label=""):
    print("=" * 70)
    print("访问:", url, label)
    cmd("Page.navigate", {"url": url}, sid)
    text = ""
    for i in range(20):
        time.sleep(wait)
        raw = ev("JSON.stringify({t:document.title,l:document.body?document.body.innerText.length:0})", sid)
        if not raw:
            continue
        v = json.loads(raw)
        if v["l"] > 100 and "稍候" not in v["t"]:
            break
    text = ev("document.body?document.body.innerText:''", sid) or ""
    links = []
    rl = ev("JSON.stringify([...document.querySelectorAll('a[href]')].map(a=>a.href))", sid)
    try:
        links = json.loads(rl or "[]")
    except Exception:
        pass
    print("  标题:", (ev("document.title", sid) or "")[:80])
    print("  正文长度:", len(text))
    print("  ---- 正文 ----")
    print(text[:2500])
    print("  ---- 链接 ----")
    seen = set()
    for l in links:
        if l not in seen:
            seen.add(l)
            print("   ", l)
    return text, links

t1, l1 = visit("https://zlib.pro/quick.php", 3.0, "（快捷入口）")
t2, l2 = visit("https://zlib.pro/account.php", 3.0, "（共享账号）")

os.makedirs("preview", exist_ok=True)
open("preview/zlibpro_quick.txt", "w", encoding="utf-8").write(
    t1 + "\n\n--- LINKS ---\n" + "\n".join(l1) + "\n\n=====ACCOUNT=====\n" + t2 + "\n\n--- LINKS ---\n" + "\n".join(l2))
print("\n已保存 preview/zlibpro_quick.txt")

# 汇总所有抽到的 zlibrary 域名
alldom = set()
for txt in (t1, t2):
    for m in re.finditer(r"\b(?:[a-z0-9][a-z0-9\-]{1,30}\.)+(?:com|net|org|sk|gd|fm|se|is|li|st|to|pro|ru|gs|cc|info|site|online|xyz|me|io|app|cc)\b", txt.lower()):
        alldom.add(m.group(0))
for l in l1 + l2:
    host = re.sub(r"^https?://", "", l).split("/")[0].lower()
    alldom.add(host)
zl = sorted(d for d in alldom if re.search(r"z-?lib|1lib|singlelogin", d))
print("=" * 70)
print("候选 Z-Library 域名:", len(zl))
for d in zl:
    print("  ", d)
