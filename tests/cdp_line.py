"""抓 zlib.pro/line.php，看它跳到哪里——真实域名就在跳转目标里。"""
import io, json, os, re, subprocess, sys, time, urllib.request
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PROFILE = os.path.abspath("preview/_cfuser")
PORT = 9339

subprocess.run(["powershell", "-NoProfile", "-Command", r"""
Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" | Where-Object {
  $_.CommandLine -and $_.CommandLine -like '*_cfuser*'
} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
"""], capture_output=True, text=True)
time.sleep(3)

proc = subprocess.Popen([
    CHROME, "--no-first-run", "--no-default-browser-check",
    "--remote-debugging-port=" + str(PORT), "--remote-allow-origins=*",
    f"--user-data-dir={PROFILE}",
    "--window-position=0,72", "--window-size=1200,1200", "about:blank",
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

def cmd(method, params=None, session=None):
    _id[0] += 1
    msg = {"id": _id[0], "method": method, "params": params or {}}
    if session:
        msg["sessionId"] = session
    ws.send(json.dumps(msg))
    while True:
        d = json.loads(ws.recv())
        if d.get("id") == _id[0]:
            if "error" in d:
                return None
            return d.get("result", {})

def ev(expr, sid):
    r = cmd("Runtime.evaluate", {"expression": expr, "returnByValue": True}, sid)
    return (r.get("result") or {}).get("value") if r else None

t = cmd("Target.createTarget", {"url": "about:blank"})
sid = cmd("Target.attachToTarget", {"targetId": t["targetId"], "flatten": True})["sessionId"]
cmd("Runtime.enable", {}, sid)
cmd("Page.enable", {}, sid)
cmd("Network.enable", {}, sid)

# 记录所有导航请求
navigations = []
def drain(wait=1.0):
    ws.settimeout(wait)
    try:
        while True:
            m = json.loads(ws.recv())
            method = m.get("method", "")
            if method == "Network.requestWillBeSent":
                url = m.get("params", {}).get("request", {}).get("url", "")
                if url:
                    navigations.append(url)
    except Exception:
        pass
    finally:
        ws.settimeout(90)

for lid in [21865, 21866]:
    print("=" * 70)
    print(f"访问 line.php?id={lid}")
    navigations.clear()
    cmd("Page.navigate", {"url": f"https://zlib.pro/line.php?id={lid}"}, sid)
    for _ in range(6):
        time.sleep(1.5)
        drain(1.0)
    drain(0.5)

    final = ev("location.href", sid)
    title = ev("document.title", sid)
    body = (ev("document.body?document.body.innerText:''", sid) or "")[:600]

    print("  最终 URL:", final)
    print("  标题:", (title or "")[:80])
    print("  跳转链:")
    seen = []
    for u in navigations:
        if u not in seen:
            seen.append(u)
    for u in seen[-12:]:
        print("    ->", u)
    print("  正文:", body[:300].replace("\n", " "))

    hosts = set()
    for u in navigations + ([final] if final else []):
        m = re.match(r"https?://([^/]+)", u or "")
        if m:
            hosts.add(m.group(1).lower())
    print("  出现过的主机:", sorted(hosts))

ws.close()
proc.terminate()
