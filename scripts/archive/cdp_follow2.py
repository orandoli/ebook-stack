"""跟随跳板抓最终落地域名（精简版，2 条线）。"""
import io, json, os, re, subprocess, sys, time, urllib.request
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PROFILE = os.path.abspath("preview/_cfuser")
PORT = 9342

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
    "--window-position=0,72", "--window-size=1100,900", "about:blank",
])

ws_url = None
for _ in range(40):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=2) as r:
            ws_url = json.loads(r.read())["webSocketDebuggerUrl"]
            break
    except Exception:
        time.sleep(0.5)
print("devtools:", bool(ws_url), flush=True)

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
        d = json.loads(ws.recv())
        if d.get("id") == _id[0]:
            return None if "error" in d else d.get("result", {})

def ev(expr, sid):
    r = cmd("Runtime.evaluate", {"expression": expr, "returnByValue": True}, sid)
    return (r.get("result") or {}).get("value") if r else None

t = cmd("Target.createTarget", {"url": "about:blank"})
sid = cmd("Target.attachToTarget", {"targetId": t["targetId"], "flatten": True})["sessionId"]
cmd("Runtime.enable", {}, sid)
cmd("Page.enable", {}, sid)
cmd("Network.enable", {}, sid)

for r_ in (93578, 78334):
    url = f"https://s.gamelives.xyz/?token=REPLACE_WITH_TOKEN&r={r_}"
    print("=" * 60, flush=True)
    print("线路", r_, flush=True)
    cmd("Page.navigate", {"url": url}, sid)
    time.sleep(6)
    final = ev("location.href", sid)
    title = ev("document.title", sid)
    body = (ev("document.body?document.body.innerText.slice(0,300):''", sid) or "").replace("\n", " ")
    print("  最终URL:", final, flush=True)
    print("  标题:", (title or "")[:60], flush=True)
    print("  正文:", body[:200], flush=True)

ws.close()
proc.terminate()
print("done", flush=True)
