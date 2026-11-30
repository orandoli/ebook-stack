r"""
harvest.py —— Z-Library 入口与账号采集（网关内模块）

原理（2026-11-29 实测确认）：
  跳板站 s.gamelives.xyz 是随机发号器：
    · r / token 参数完全不校验（填错、不填、负数、字母，一律 200）
    · 每次请求返回一套不同的 {remix_userid, remix_userkey}
    · 15 次请求 → 15 个不同账号，命中率 100%
    · 同一 r 连打三次给三个不同账号 → r 无意义
  响应页 JS 里写死 defaultTarget 就是真实入口：
    https://<入口域名>/?remix_userid=<uid>&remix_userkey=<key>
  再打该域名的 /eapi/info/domains 拿官方认可的域名清单。

命令行：
  python harvest.py                 # 采 20 个
  python harvest.py -n 60 -w 8      # 60 个，8 线程
  python harvest.py --feed-pool     # 顺便灌进账号池
  python harvest.py --json
"""
import argparse
import base64
import io
import json
import os
import random
import re
import shlex
import shutil
import ssl
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _home_dir() -> Path:
    if os.environ.get("ZLIB_HOME"):
        return Path(os.environ["ZLIB_HOME"])
    home = os.environ.get("HOME", "")
    if home.replace("\\", "/").startswith("/home/"):
        return Path(home)
    return PROJECT_ROOT / "data" / "zlib-home"


HOME = _home_dir()


def _store_dir() -> Path:
    """决定采集结果存哪。

    优先级：ZWEB_DOMAINS_FILE > HARVEST_DIR > 容器内 HOME(/home/zlib)
             > 项目 data/ 目录（宿主机直接跑时）
    """
    explicit = os.environ.get("ZWEB_DOMAINS_FILE")
    if explicit:
        return Path(explicit).parent
    if os.environ.get("HARVEST_DIR"):
        return Path(os.environ["HARVEST_DIR"])
    home = os.environ.get("HOME", "")
    if home:
        p = Path(home)
        # 容器里 HOME=/home/zlib；宿主机上 HOME 是 C:\Users\x，不该往那写
        if p.as_posix().startswith("/home/") and p.exists():
            return p
    return PROJECT_ROOT / "data" / "harvest"


STORE_DIR = _store_dir()
DOMAINS_FILE = Path(os.environ.get("ZWEB_DOMAINS_FILE") or (STORE_DIR / "domains.json"))
ACCOUNTS_FILE = Path(os.environ.get("ZWEB_ACCOUNTS_FILE") or (STORE_DIR / "accounts.json"))
GATEWAY = os.environ.get("ZWEB_URL", "http://127.0.0.1:8090")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36")

HOP_URL = "https://s.gamelives.xyz/?token={token}&r={r}"

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def _proxy_url() -> str:
    """采集走哪个代理：ZLIB_PROXY > HTTPS_PROXY > HTTP_PROXY。"""
    for k in ("ZLIB_PROXY", "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
        v = (os.environ.get(k) or "").strip()
        if v and v.lower().startswith(("http://", "https://", "socks5://", "socks5h://")):
            return v
    return ""


def _apply_proxy_env(env: dict) -> dict:
    """把当前代理写进子进程环境（zlib CLI 认 ZLIB_PROXY / HTTPS_PROXY）。"""
    pu = _proxy_url()
    if pu:
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY",
                  "http_proxy", "https_proxy", "all_proxy", "ZLIB_PROXY"):
            env[k] = pu
    return env


def _opener():
    pu = _proxy_url()
    if not pu:
        return None
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": pu, "https": pu}))


def http_get(url, timeout=15, maxbytes=400000):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
        op = _opener()
        opener = op.open if op else urllib.request.urlopen
        with opener(req, timeout=timeout, context=CTX) as r:
            return r.status, r.read(maxbytes).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, exc.read(maxbytes).decode("utf-8", "replace")
        except Exception:
            return exc.code, ""
    except Exception as exc:
        return None, str(exc)[:150]


def parse_hop(html):
    """从跳板页抽出入口域名 + 账号。"""
    m = re.search(r"defaultTarget\s*:\s*[\"']([^\"']+)[\"']", html)
    if not m:
        m = re.search(r"[?&]url=([^&\"'\s]+)", html)
    if not m:
        return None
    target = urllib.parse.unquote(m.group(1))
    host_m = re.match(r"https?://([^/]+)", target)
    uid = re.search(r"remix_userid=([0-9]+)", target)
    key = re.search(r"remix_userkey=([0-9a-fA-F]+)", target)
    if not host_m or not uid or not key:
        return None
    return {"host": host_m.group(1).lower(), "userId": uid.group(1),
            "userKey": key.group(1), "target": target}


def one_shot(_i=0):
    token_path = HOME / ".harvest-hop-token"
    try:
        token = token_path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        token = ""
    url = HOP_URL.format(token=urllib.parse.quote(token, safe=""), r=random.randint(1, 10 ** 7))
    st, html = http_get(url)
    return parse_hop(html) if st == 200 else None


def collect_accounts(n, workers=4):
    """并发打 n 次，去重后返回账号列表。"""
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        got = list(ex.map(one_shot, range(n)))
    out, seen = [], set()
    for a in got:
        if not a:
            continue
        k = (a["host"], a["userId"])
        if k in seen:
            continue
        seen.add(k)
        out.append(a)
    return out


def fetch_official_domains(host):
    st, body = http_get("https://" + host + "/eapi/info/domains", timeout=12)
    if st != 200 or not body.strip().startswith("{"):
        return []
    try:
        j = json.loads(body)
    except Exception:
        return []
    return [d.get("domain") for d in j.get("domains", []) if d.get("domain")]


def _default_probe(domain):
    """没注入 probe 时的退化实现（只做 DNS + 一次 EAPI 探测）。"""
    host = re.sub(r"^https?://", "", domain).split("/")[0]
    st, body = http_get("https://" + host + "/eapi/info/domains", timeout=10)
    ok = st == 200 and body.strip().startswith("{")
    return {"domain": domain, "ok": ok,
            "verdict": "eapi" if ok else "unknown",
            "label": "可用" if ok else "未知"}


def harvest(n=20, workers=4, probe=None):
    """跑一轮采集，返回结构化结果。probe 可注入 zweb.app.probe_domain。"""
    t0 = time.time()
    probe = probe or _default_probe
    res = {"startedAt": int(t0), "asked": n, "workers": workers,
           "accounts": [], "accountCount": 0, "yieldRate": 0.0,
           "entries": {}, "officialDomains": [], "checked": [], "ok": [],
           "errors": []}

    accounts = collect_accounts(n, workers)
    res["accounts"] = accounts
    res["accountCount"] = len(accounts)
    res["yieldRate"] = round(len(accounts) / n * 100, 1) if n else 0.0

    for a in accounts:
        e = res["entries"].setdefault(a["host"], {"host": a["host"], "accounts": []})
        e["accounts"].append({"userId": a["userId"], "userKey": a["userKey"]})

    for host in list(res["entries"].keys()):
        doms = fetch_official_domains(host)
        res["entries"][host]["officialDomains"] = doms
        for d in doms:
            if d not in res["officialDomains"]:
                res["officialDomains"].append(d)

    seen = set()
    for host in list(res["entries"].keys()) + res["officialDomains"]:
        if host in seen:
            continue
        seen.add(host)
        try:
            pr = probe("https://" + host)
        except Exception as exc:
            pr = {"domain": "https://" + host, "verdict": "unknown", "ok": False,
                  "detail": str(exc)[:150]}
        res["checked"].append(pr)

    res["ok"] = [c["domain"] for c in res["checked"] if c.get("ok")]
    res["finishedAt"] = int(time.time())
    res["durationSec"] = round(time.time() - t0, 1)
    return res


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def save(res):
    """写 domains.json（含历史）与 accounts.json（累积去重）。"""
    for f in (DOMAINS_FILE, ACCOUNTS_FILE):
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass

    hist = []
    if DOMAINS_FILE.exists():
        try:
            hist = json.loads(DOMAINS_FILE.read_text(encoding="utf-8")).get("history", [])
        except Exception:
            hist = []
    hist = (hist + [res])[-50:]
    _atomic_write(DOMAINS_FILE, json.dumps({"latest": res, "history": hist},
                                           ensure_ascii=False, indent=2))

    accs = []
    if ACCOUNTS_FILE.exists():
        try:
            accs = json.loads(ACCOUNTS_FILE.read_text(encoding="utf-8")).get("accounts", [])
        except Exception:
            accs = []
    seen = {(a.get("host"), a.get("userId")) for a in accs}
    now = int(time.time())
    added = 0
    for a in res["accounts"]:
        k = (a["host"], a["userId"])
        if k not in seen:
            seen.add(k)
            accs.append({"host": a["host"], "userId": a["userId"],
                         "userKey": a["userKey"], "foundAt": now})
            added += 1
    _atomic_write(ACCOUNTS_FILE, json.dumps({"accounts": accs, "count": len(accs)},
                                            ensure_ascii=False, indent=2))
    return {"domainsFile": str(DOMAINS_FILE), "accountsFile": str(ACCOUNTS_FILE),
            "accountsTotal": len(accs), "accountsAdded": added}


def _write_netscape(host, uid, key, path):
    """写 Netscape 格式 cookie 文件（zlib login --cookies 要吃这个）。"""
    content = "\n".join([
        "# Netscape HTTP Cookie File",
        "\t".join(["." + host, "TRUE", "/", "TRUE", "0", "remix_userid", str(uid)]),
        "\t".join(["." + host, "TRUE", "/", "TRUE", "0", "remix_userkey", str(key)]),
    ]) + "\n"
    Path(path).write_text(content, encoding="utf-8", newline="\n")
    return path


def _pool_id(host):
    return re.sub(r"[^A-Za-z0-9_\-]", "-", host)[:30]


def _auth_headers() -> dict:
    headers = {"Content-Type": "application/json"}
    user = os.environ.get("ZWEB_USER", "").strip()
    pw = os.environ.get("ZWEB_PASS", "").strip()
    if user:
        tok = base64.b64encode((user + ":" + pw).encode("utf-8")).decode("ascii")
        headers["Authorization"] = "Basic " + tok
    return headers


def _zlib_cmd() -> list:
    raw = (os.environ.get("ZLIB_BIN") or os.environ.get("ZWEB_ZLIB_BIN") or "zlib").strip()
    if not raw:
        return ["zlib"]
    try:
        parts = shlex.split(raw, posix=(os.name != "nt"))
    except ValueError:
        parts = raw.split()
    return [p.strip('"') for p in parts] or ["zlib"]


def _parse_json(text: str):
    t = (text or "").strip()
    if not t:
        return None
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    dec = json.JSONDecoder()
    for m in re.finditer(r"[\[{]", t):
        try:
            obj, _ = dec.raw_decode(t, m.start())
            if isinstance(obj, (dict, list)):
                return obj
        except json.JSONDecodeError:
            continue
    return None


def provision_pool(res, home_root=None, per_host=3, gateway=None, register=None, aid_map=None):
    """把采集到的账号「真正」装进池：mirrors add + login，让池条目能直接用。

    这是采集与池之间缺的那一环：
      feed_pool 只建了池条目（有域名、没 session）→ probe 显示 not logged in
      provision 在此基础上补 mirrors + cookie 登录 → 条目变成可用
    """
    import subprocess

    home_root = Path(home_root or (HOME / "accounts"))
    gateway = gateway or GATEWAY
    zlib_cmd = _zlib_cmd()
    ok_hosts = {re.sub(r"^https?://", "", d) for d in res.get("ok", [])}
    done, failed = [], []

    by_host = {}
    for a in res.get("accounts", []):
        by_host.setdefault(a["host"], []).append(a)

    for host, accs in by_host.items():
        if host not in ok_hosts:
            failed.append({"host": host, "reason": "域名体检未通过，不装"})
            continue

        aid = (aid_map or {}).get(host) or _pool_id(host)
        acct_home = home_root / aid
        try:
            acct_home.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            failed.append({"host": host, "reason": "建目录失败: " + str(exc)[:80]})
            continue

        logged = 0
        # 0) 已有 session 时先检查配额是否健康，避免覆盖现有可用号
        existing_sess = acct_home / ".config" / "zlib" / "session.json"
        if existing_sess.exists():
            cur_env = _apply_proxy_env(dict(os.environ))
            cur_env["HOME"] = str(acct_home)
            try:
                pf0 = subprocess.run([*zlib_cmd, "profile", "--json"],
                                     stdin=subprocess.DEVNULL,
                                     capture_output=True, text=True, timeout=60, env=cur_env)
                prof0 = _parse_json(pf0.stdout) if pf0.returncode == 0 else None
                if isinstance(prof0, dict):
                    left0 = prof0.get("daily_remaining")
                    if left0 is None or int(left0) > 0:
                        logged = 1
            except Exception:
                pass

        # 1) & 2) 在隔离临时 HOME 里逐个试登，验证可用且有余量后才原子落入目标 HOME
        mirror_err = ""
        if not logged:
            for a in accs[:per_host]:
                try:
                    with tempfile.TemporaryDirectory() as td:
                        td_path = Path(td)
                        trial_env = _apply_proxy_env(dict(os.environ))
                        trial_env["HOME"] = td

                        m = subprocess.run([*zlib_cmd, "mirrors", "add", host, "--yes"],
                                           stdin=subprocess.DEVNULL,
                                           capture_output=True, text=True, timeout=90, env=trial_env)
                        if m.returncode != 0:
                            if not mirror_err:
                                mirror_err = "mirrors add 失败: " + (m.stderr or m.stdout)[:120]
                            continue

                        ck = td_path / (".cookie-" + str(a["userId"]) + ".txt")
                        _write_netscape(host, a["userId"], a["userKey"], ck)
                        lg = subprocess.run(
                            [*zlib_cmd, "login", "--cookies", str(ck), "--domain", "https://" + host],
                            stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=90, env=trial_env)
                        try:
                            ck.unlink()
                        except OSError:
                            pass
                        if lg.returncode != 0:
                            continue

                        pf = subprocess.run([*zlib_cmd, "profile", "--json"],
                                            stdin=subprocess.DEVNULL,
                                            capture_output=True, text=True, timeout=60, env=trial_env)
                        if pf.returncode != 0:
                            continue
                        prof = _parse_json(pf.stdout)
                        if not isinstance(prof, dict):
                            continue
                        left = prof.get("daily_remaining")
                        if left is not None and int(left) <= 0:
                            continue  # 额度用光的号不进池，也不覆盖原有 session

                        src_cfg = td_path / ".config" / "zlib"
                        dst_cfg = acct_home / ".config" / "zlib"
                        if src_cfg.exists():
                            dst_cfg.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copytree(src_cfg, dst_cfg, dirs_exist_ok=True)
                        logged = 1
                        break
                except Exception:
                    continue

        if not logged:
            reason = mirror_err or ("试了 %d 个账号都没登上" % min(per_host, len(accs)))
            failed.append({"host": host, "reason": reason})
            continue

        # 4) 池条目本身（有 session 之后 probe 才会 green）
        payload = {"id": aid, "domain": "https://" + host,
                   "label": "harvest:" + host, "enabled": True}
        try:
            if register is not None:
                register(payload)
            else:
                req = urllib.request.Request(
                    gateway + "/api/pool/account",
                    data=json.dumps(payload).encode(),
                    headers=_auth_headers())
                with urllib.request.urlopen(req, timeout=20) as resp:
                    json.loads(resp.read().decode())
            done.append({"id": aid, "host": host, "accountsTried": min(per_host, len(accs))})
        except Exception as exc:
            failed.append({"host": host, "reason": "入池失败: " + str(exc)[:120]})

    res.setdefault("provisioned", done)
    res.setdefault("provisionFailed", failed)
    return done, failed


def feed_pool(res, gateway=None):
    """把可用入口加进网关账号池。"""
    gateway = gateway or GATEWAY
    ok_hosts = {re.sub(r"^https?://", "", d) for d in res.get("ok", [])}
    headers = _auth_headers()
    fed = []
    for host in res["entries"]:
        if host not in ok_hosts:
            continue
        aid = re.sub(r"[^A-Za-z0-9_\-]", "-", host)[:30]
        payload = {"id": aid, "domain": "https://" + host,
                   "label": "harvest:" + host, "enabled": True}
        try:
            req = urllib.request.Request(
                gateway + "/api/pool/account",
                data=json.dumps(payload).encode(),
                headers=headers)
            with urllib.request.urlopen(req, timeout=20) as resp:
                json.loads(resp.read().decode())
            fed.append(aid)
        except Exception as exc:
            res["errors"].append({"feed": aid, "error": str(exc)[:150]})
    return fed


def main():
    ap = argparse.ArgumentParser(description="Z-Library 入口与账号采集")
    ap.add_argument("-n", "--count", type=int, default=20)
    ap.add_argument("-w", "--workers", type=int, default=4)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--feed-pool", action="store_true",
                    help="只建池条目（有域名无 session）")
    ap.add_argument("--provision", action="store_true",
                    help="建池条目 + mirrors add + cookie 登录（条目真正可用）")
    ap.add_argument("--per-host", type=int, default=3,
                    help="每个入口最多试几个账号登录（默认 3）")
    args = ap.parse_args()

    probe = None
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from app import probe_domain as probe  # noqa: N813
    except Exception:
        probe = None

    res = harvest(args.count, args.workers, probe=probe)
    info = save(res)
    fed = []
    if args.provision:
        done, failed = provision_pool(res, per_host=args.per_host)
        fed = [d["id"] for d in done]
        info["provisioned"] = done
        info["provisionFailed"] = failed
    elif args.feed_pool:
        fed = feed_pool(res)

    if args.json:
        print(json.dumps({"result": res, "store": info, "fed": fed},
                         ensure_ascii=False, indent=2))
        return 0

    print("=" * 64)
    print(f"采集完成：{res['durationSec']}s（{res['asked']} 次 / {res['workers']} 线程）")
    print(f"账号 {res['accountCount']} 个，命中率 {res['yieldRate']}%，累计 {info['accountsTotal']}（新增 {info['accountsAdded']}）")
    for host, e in res["entries"].items():
        print(f"入口 {host}  本次账号 {len(e['accounts'])}")
        print(f"  官方域名 {', '.join(e.get('officialDomains') or []) or '(无)'}")
    print("域名体检:")
    for c in res["checked"]:
        print(f"  {'✓' if c.get('ok') else '✗'} {c['domain']:<42} {c.get('verdict')}")
    print(f"可用 {len(res['ok'])} 个：{', '.join(res['ok']) or '(无)'}")
    if fed:
        print(f"已灌入账号池：{', '.join(fed)}")
    print(f"存档：{info['domainsFile']}")
    print(f"账号库：{info['accountsFile']}")
    return 0


if __name__ == "__main__":
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.exit(main())
