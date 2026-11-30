r"""本地预览：打桩 zlib，预置队列数据，跑在 8091，用于看 UI 长什么样。

跑法：python scripts\archive\serve_stub.py
"""
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tests" / ".preview"
os.environ["HOME"] = str(TMP / "home")
os.environ["ZLIB_DOWNLOAD_DIR"] = str(TMP / "downloads")
os.environ["STATIC_DIR"] = str(ROOT / "zweb" / "static")
os.environ["ZWEB_DOMAINS_FILE"] = str(ROOT / "data" / "domains.json")
os.environ["ZWEB_ACCOUNTS_FILE"] = str(ROOT / "data" / "accounts.json")
os.environ.pop("ZWEB_USER", None)
sys.path.insert(0, str(ROOT / "zweb"))
import app as za  # noqa: E402

BOOKS = [
    {"id": "115066162:e9f13b", "title": "三体", "author": "刘慈欣", "year": "2008",
     "extension": "epub", "filesize": 1258291, "language": "chinese"},
    {"id": "220145887:4c1a88", "title": "黑暗森林（三体 II）", "author": "刘慈欣", "year": "2008",
     "extension": "epub", "filesize": 2097152, "language": "chinese"},
    {"id": "331290044:9ab2f1", "title": "死神永生（三体 III）", "author": "刘慈欣", "year": "2010",
     "extension": "pdf", "filesize": 4194304, "language": "chinese"},
    {"id": "442318877:1c7d3e", "title": "The Three-Body Problem", "author": "Cixin Liu", "year": "2014",
     "extension": "epub", "filesize": 943718, "language": "english"},
    {"id": "553401226:5f0a22", "title": "球状闪电", "author": "刘慈欣", "year": "2004",
     "extension": "mobi", "filesize": 734003, "language": "chinese"},
    {"id": "664512339:7b3c19", "title": "超新星纪元", "author": "刘慈欣", "year": "2003",
     "extension": "epub", "filesize": 838860, "language": "chinese"},
]


BROKEN = {"acc-2"}  # acc-2 模拟被墙/掉登录


async def fake_run(args, timeout=90.0, account=None):
    cmd = args[0] if args else ""
    if cmd in ("profile", "search", "download") and account in BROKEN:
        return 3, "", "authorization failed: session expired"
    if cmd == "version":
        return 0, "zlib 0.0.16\n", ""
    if cmd == "profile":
        who = (account or "dad") + "@example.com"
        quota = {"downloadsToday": 3, "downloadLimit": 10}
        if account == "acc-3":
            quota = {"downloadsToday": 10, "downloadLimit": 10}
        return 0, json.dumps(dict(email=who, **quota)), ""
    if cmd == "doctor":
        return 0, ("probing 8 candidate domains...\n"
                   "  https://z-lib.gd          reachable  eapi 12ms\n"
                   "  https://1lib.sk           reachable  eapi 38ms\n"
                   "  https://z-library.sk      timeout\n"
                   "  https://z-lib.fm          diamwall-challenge\n"), ""
    if cmd == "search":
        return 0, json.dumps({"results": BOOKS, "total": len(BOOKS)}, ensure_ascii=False), ""
    if cmd == "download":
        ref = args[1]
        d = Path(os.environ["ZLIB_DOWNLOAD_DIR"])
        d.mkdir(parents=True, exist_ok=True)
        p = d / ("三体 - 刘慈欣 %s.epub" % ref.replace(":", "-"))
        p.write_text("preview", encoding="utf-8")
        return 0, json.dumps({"id": ref, "name": p.name, "path": str(p),
                              "size": p.stat().st_size}, ensure_ascii=False), ""
    if cmd == "login":
        sess = za.account_home(account) / ".config" / "zlib" / "session.json"
        sess.parent.mkdir(parents=True, exist_ok=True)
        sess.write_text(json.dumps({"stub": True, "account": account or "default"}), encoding="utf-8")
        return 0, "session saved\n", ""
    return 2, "", "unknown"


za.run = fake_run

# 预置账号池：1 个正常、1 个掉登录、1 个配额用尽
za.save_pool([
    {"id": "acc-1", "domain": "https://dad-main.z-lib.gs", "label": "主号", "enabled": True},
    {"id": "acc-2", "domain": "https://dad-bak.z-lib.gs", "label": "备用", "enabled": True},
    {"id": "acc-3", "domain": "https://dad-third.z-lib.gs", "label": "小号", "enabled": True},
])
for a in ("acc-1", "acc-2", "acc-3"):
    home_dir = za.account_home(a)
    home_dir.mkdir(parents=True, exist_ok=True)
    sess_file = home_dir / ".config" / "zlib" / "session.json"
    if a in BROKEN:
        if sess_file.exists():
            sess_file.unlink()
    else:
        sess_file.parent.mkdir(parents=True, exist_ok=True)
        sess_file.write_text(json.dumps({"stub": True, "account": a}), encoding="utf-8")

# 预置队列和已落盘文件，截图时能看到真实状态
now = time.time()
za.JOBS["j1"] = {"id": "j1", "ref": "115066162:e9f13b", "status": "done",
                 "name": "三体.epub", "path": "/downloads/三体 - 刘慈欣.epub",
                 "size": 1258291, "startedAt": now - 40, "endedAt": now - 12}
za.JOBS["j2"] = {"id": "j2", "ref": "220145887:4c1a88", "status": "running",
                 "startedAt": now - 5}
DL = Path(os.environ["ZLIB_DOWNLOAD_DIR"])
DL.mkdir(parents=True, exist_ok=True)
for nm, sz in [("三体 - 刘慈欣.epub", 1258291), ("The Three-Body Problem.epub", 943718)]:
    (DL / nm).write_bytes(b"x" * 32)

import uvicorn  # noqa: E402

def _free_port(port: int, tries: int = 30) -> bool:
    """等端口释放，避免上一个进程刚退、8091 还在 TIME_WAIT 时绑不上。"""
    import socket
    for _ in range(tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
                return True
            except OSError:
                time.sleep(1)
    return False


if __name__ == "__main__":
    if not _free_port(8091):
        print("8091 被占用，先把上一个预览进程关掉", flush=True)
        sys.exit(2)
    print("preview on http://127.0.0.1:8091/", flush=True)
    uvicorn.run(za.app, host="127.0.0.1", port=8091, log_level="warning")
