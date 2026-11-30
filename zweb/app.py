
"""
zweb —— Z-Library 网页网关
把 heartleo/zlib 的 CLI 包成 HTTP API + 单页前端，
下载直接落到 /downloads（= 宿主 data/ingest），CWA 自动入库。

支持「账号池」：每个账号 = 一个专属域名 + 一份独立 session（HOME 隔离），
域名和账号 1:1 绑定，搜索/下载时自动挑可用账号，失败自动换下一个。
"""
import asyncio
import hashlib
import ipaddress
import json
import os
import re
import secrets
import shlex
import shutil
import socket
import ssl
import stat
import urllib.error
import urllib.parse
import urllib.request
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Optional

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel

HOME = Path(os.environ.get("HOME", "/home/zlib"))
DL_DIR = Path(os.environ.get("ZLIB_DOWNLOAD_DIR", "/downloads"))
LOCAL_DL_DIR = Path(os.environ.get("ZLIB_LOCAL_DL_DIR", str(HOME / "local-downloads")))
DEFAULT_DOMAIN = os.environ.get("ZLIB_DOMAIN", "").strip()
ZWEB_USER = os.environ.get("ZWEB_USER", "").strip()
ZWEB_PASS = os.environ.get("ZWEB_PASS", "").strip()
STATIC_DIR = os.environ.get("STATIC_DIR", "/app/static")
LANDING_DIR = os.environ.get("LANDING_DIR", "/app/landing")
UI_UPDATE_FILE = Path(os.environ.get("ZWEB_UI_UPDATE_FILE", str(HOME / "ui_update.json")))

ACCOUNTS_DIR = HOME / "accounts"
POOL_FILE = HOME / "pool.json"


def _envflag(name: str, default: str = "1") -> bool:
    return (os.environ.get(name, default) or "").strip().lower() not in ("0", "false", "no", "off", "")


def _envint(name: str, default: int) -> int:
    try:
        return int(str(os.environ.get(name, default)).strip())
    except (TypeError, ValueError):
        return default


# 失效账号自动清理
AUTO_PRUNE = _envflag("ZWEB_AUTO_PRUNE", "1")
PRUNE_MAX_FAILS = max(1, _envint("ZWEB_AUTO_PRUNE_FAILS", 2))
PRUNE_GRACE_SEC = max(0, _envint("ZWEB_PRUNE_GRACE_SEC", 300))
PRUNE_ZERO_QUOTA = _envflag("ZWEB_PRUNE_ZERO_QUOTA", "1")
UI_UPDATE_ALLOW_LOCAL = _envflag("UI_UPDATE_ALLOW_LOCAL", "0")
# 认证失效类错误：命中即认为号本身废了，不靠次数
_AUTH_DEAD_RE = re.compile(
    r"not logged|authoriz|unauthor|\b(401|403)\b|forbidden|session expired|"
    r"invalid token|login required",
    re.I,
)
# --------------------------- 代理池 ---------------------------

PROXIES_FILE = Path(os.environ.get("ZWEB_PROXIES_FILE", str(HOME / "proxies.json")))

PROXY_DEFAULT = {
    "enabled": False,
    "mode": "pool",           # pool | clash
    "proxies": [],
    "clash": {
        "enabled": False,
        "api": "",
        "secret": "",
        "proxyUrl": "",
        "group": "",
    },
}

PROXY_SCHEMES = ("http://", "https://", "socks5://", "socks5h://")


def _valid_proxy_url(url: str) -> bool:
    u = (url or "").strip()
    if not u or len(u) > 500:
        return False
    if any(ch in u for ch in ("\n", "\r", " ", "\t")):
        return False
    return u.lower().startswith(PROXY_SCHEMES)


def _mask_proxy_url(url: str) -> str:
    """user:pass@host -> user:***@host，避免把凭据发到前端。"""
    u = (url or "").strip()
    if "@" not in u:
        return u
    head, _, tail = u.rpartition("@")
    scheme_sep = head.find("://")
    if scheme_sep >= 0:
        scheme = head[:scheme_sep + 3]
        cred = head[scheme_sep + 3:]
    else:
        scheme, cred = "", head
    if ":" in cred:
        user, _, _pwd = cred.partition(":")
        return scheme + user + ":***@" + tail
    return scheme + "***@" + tail


def load_proxies() -> dict:
    if not PROXIES_FILE.exists():
        return json.loads(json.dumps(PROXY_DEFAULT))
    try:
        data = json.loads(PROXIES_FILE.read_text(encoding="utf-8"))
    except Exception:
        return json.loads(json.dumps(PROXY_DEFAULT))
    out = json.loads(json.dumps(PROXY_DEFAULT))
    if isinstance(data, dict):
        out.update({k: v for k, v in data.items() if k in ("enabled", "mode", "proxies", "clash")})
        if not isinstance(out.get("proxies"), list):
            out["proxies"] = []
        if not isinstance(out.get("clash"), dict):
            out["clash"] = dict(PROXY_DEFAULT["clash"])
        else:
            merged = dict(PROXY_DEFAULT["clash"])
            merged.update(out["clash"])
            out["clash"] = merged
    return out


def save_proxies(cfg: dict) -> None:
    PROXIES_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = PROXIES_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(PROXIES_FILE)


def _enabled_proxies(cfg=None) -> list:
    cfg = cfg or load_proxies()
    return [p for p in cfg.get("proxies", []) if p.get("enabled", True) and _valid_proxy_url(p.get("url", ""))]


def _pick_proxy(exclude_ids=None):
    """按最久未用挑一个代理；没有可用代理返回 None。"""
    cfg = load_proxies()
    if not cfg.get("enabled"):
        return None
    exclude = set(exclude_ids or [])
    cands = [p for p in _enabled_proxies(cfg) if p.get("id") not in exclude]
    if not cands:
        return None
    cands.sort(key=lambda p: (float(p.get("lastUsed") or 0),
                              int(p.get("failCount") or 0)))
    return cands[0]


def _touch_proxy(pid: str, ok: bool, err: str = "", latency_ms: Optional[int] = None) -> None:
    if not pid:
        return
    cfg = load_proxies()
    for p in cfg.get("proxies", []):
        if p.get("id") == pid:
            p["lastUsed"] = time.time()
            if ok:
                p["lastOk"] = time.time()
                p["failCount"] = 0
                p.pop("lastError", None)
                if latency_ms is not None:
                    p["latencyMs"] = int(latency_ms)
            else:
                p["failCount"] = int(p.get("failCount") or 0) + 1
                p["lastError"] = (err or "")[:200]
            break
    save_proxies(cfg)


def _active_proxy_url() -> str:
    """当前该用的代理 URL（未启用则为空）。"""
    cfg = load_proxies()
    if not cfg.get("enabled"):
        return ""
    if cfg.get("mode") == "clash":
        return str((cfg.get("clash") or {}).get("proxyUrl") or "").strip()
    p = _pick_proxy()
    return str(p.get("url") or "") if p else ""


def _proxy_env(proxy_url: str) -> dict:
    if not proxy_url:
        return {}
    return {
        "HTTP_PROXY": proxy_url, "HTTPS_PROXY": proxy_url, "ALL_PROXY": proxy_url,
        "http_proxy": proxy_url, "https_proxy": proxy_url, "all_proxy": proxy_url,
        "ZLIB_PROXY": proxy_url,
    }

PRUNE_LOG: list = []


def _split_bin(raw: str):
    """拆出可执行文件 argv；Windows 上 posix=False，免得反斜杠被当转义吃掉。"""
    raw = (raw or "").strip()
    if not raw:
        return ["zlib"]
    try:
        parts = shlex.split(raw, posix=(os.name != "nt"))
    except ValueError:
        parts = raw.split()
    return [p.strip('"') for p in parts] or ["zlib"]


ZLIB_BIN = _split_bin(os.environ.get("ZLIB_BIN", "zlib"))

app = FastAPI(title="zweb", docs_url=None, redoc_url=None)
security = HTTPBasic(auto_error=False)

JOBS: dict = {}
_TASKS: set = set()

# 这些错误出现时，说明该账号这次不该再用了，可以换下一个账号
_ROTATE_RE = re.compile(
    r"authoriz|unauthor|\b(401|403|429)\b|forbidden|login required|not logged|"
    r"quota|limit reached|too many|daily limit|"
    r"timeout|timed out|deadline|connection|refused|reset|unreachable|"
    r"no such host|dns|tls|handshake|eof|network",
    re.I,
)


def auth(cred: Optional[HTTPBasicCredentials] = Depends(security)):
    if not ZWEB_USER:
        return True
    if cred and secrets.compare_digest(cred.username, ZWEB_USER) and secrets.compare_digest(cred.password, ZWEB_PASS):
        return True
    raise HTTPException(status_code=401, detail="need auth",
                        headers={"WWW-Authenticate": "Basic realm=zweb"})


# --------------------------- 账号池 ---------------------------

def _safe_id(aid: str) -> str:
    aid = re.sub(r"[^A-Za-z0-9_\-]", "", (aid or "").strip())
    if not aid:
        raise HTTPException(400, "账号 id 只能用字母数字-_")
    return aid[:40]


def account_home(aid: Optional[str]) -> Path:
    """每个账号一套独立 HOME，session 互不覆盖。"""
    if not aid:
        return HOME
    return ACCOUNTS_DIR / _safe_id(aid)


def load_pool() -> list:
    if not POOL_FILE.exists():
        return []
    try:
        data = json.loads(POOL_FILE.read_text(encoding="utf-8"))
        accts = data.get("accounts", []) if isinstance(data, dict) else data
        return [a for a in accts if isinstance(a, dict) and a.get("id")]
    except Exception:
        return []


def save_pool(accounts: list) -> None:
    POOL_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = POOL_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"accounts": accounts}, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    tmp.replace(POOL_FILE)


def pool_accounts(include_disabled: bool = False) -> list:
    return [a for a in load_pool() if include_disabled or a.get("enabled", True)]


def _order(accounts: list, prefer: Optional[str] = None) -> list:
    """prefer 优先，其余按「最久没用」排，形成轮询。"""
    if prefer:
        head = [a for a in accounts if a["id"] == prefer]
        tail = [a for a in accounts if a["id"] != prefer]
        return head + sorted(tail, key=lambda a: a.get("lastUsed", 0))
    return sorted(accounts, key=lambda a: a.get("lastUsed", 0))


def _touch(aid: str, ok: bool, err: str = "") -> None:
    """记录一次调用结果；成功清错误并把连续失败计数归零。"""
    if not aid:
        return
    accts = load_pool()
    for a in accts:
        if a["id"] == aid:
            a["lastUsed"] = time.time()
            if ok:
                a["lastOk"] = time.time()
                a.pop("lastError", None)
                a["failCount"] = 0
            else:
                a["lastError"] = (err or "")[:300]
                a["failCount"] = int(a.get("failCount") or 0) + 1
            break
    save_pool(accts)


def _remove_account_entry(aid: str, reason: str = "") -> bool:
    """从池里删掉一个账号，并清掉它独立的 HOME 目录。

    安全约束：aid 必须非空，且解析出的目录必须落在 ACCOUNTS_DIR 之内。
    绝不能因为 aid 为空或路径穿越而删到主 HOME。
    """
    aid = (aid or "").strip()
    if not aid:
        return False

    accts = load_pool()
    keep = [a for a in accts if a.get("id") != aid]
    if len(keep) == len(accts):
        return False  # 池里本来就没有这个号
    save_pool(keep)

    # 只删账号自己的 HOME，且必须确认在 accounts/ 下面
    try:
        home = account_home(aid).resolve()
        root = ACCOUNTS_DIR.resolve()
        if home != root and root in home.parents:
            shutil.rmtree(home, ignore_errors=True)
    except Exception:
        pass

    PRUNE_LOG.append({"at": int(time.time()), "id": aid, "reason": (reason or "")[:200]})
    del PRUNE_LOG[:-30]
    return True


def _should_prune(acct: dict, probed: Optional[dict],
                  *, ignore_grace: bool = False) -> str:
    """判断一个账号该不该清掉。返回中文原因；空串表示保留。"""
    if not acct or not acct.get("id"):
        return ""

    # 宽限期：刚加进来的号先别动（用户可能正在贴 Cookie）
    if not ignore_grace:
        added = float(acct.get("addedAt") or 0)
        if added and (time.time() - added) < PRUNE_GRACE_SEC:
            return ""

    label = str(acct.get("label") or "")
    fails = int(acct.get("failCount") or 0)
    is_harvest = label.startswith("harvest:")

    if probed is not None:
        if probed.get("ok"):
            # 能登录但配额 0：采集临时号直接清；手动号留着等明天恢复
            prof = probed.get("profile") or {}
            left = prof.get("daily_remaining")
            if left is not None and PRUNE_ZERO_QUOTA:
                try:
                    if int(left) <= 0 and (ignore_grace or is_harvest):
                        return "今日配额已用尽(0)"
                except (TypeError, ValueError):
                    pass
            return ""

        err = str(probed.get("error") or "") + " " + str(probed.get("lastError") or "")
        if not probed.get("hasSession") or _AUTH_DEAD_RE.search(err):
            return "认证失效/未登录"
        if fails >= PRUNE_MAX_FAILS:
            return "连续探测失败"
        if ignore_grace:
            return "状态异常"
        return ""

    # 没有探测结果：run_pooled 失败后调用
    err = str(acct.get("lastError") or "")
    if acct.get("lastOk") and _AUTH_DEAD_RE.search(err):
        return "会话已失效"
    if fails >= PRUNE_MAX_FAILS:
        return "连续失败 %d 次" % fails
    return ""


def _prune_pool_sync(probes: Optional[list] = None,
                     *, ignore_grace: bool = False) -> list:
    """按探测结果清理池，返回被清掉的 [{id, domain, reason}]。"""
    accts = pool_accounts(include_disabled=True)
    order = [a.get("id") for a in accts]
    # 兼容「已移除」与「探测顺序」两种调用方式
    probe_map: dict = {}
    if probes:
        for p in probes:
            if isinstance(p, dict) and p.get("id"):
                probe_map[p["id"]] = p

    pruned = []
    for a in accts:
        aid = a.get("id")
        if not aid:
            continue
        reason = _should_prune(a, probe_map.get(aid), ignore_grace=ignore_grace)
        if not reason:
            continue
        if _remove_account_entry(aid, reason):
            pruned.append({"id": aid, "domain": a.get("domain", ""), "reason": reason})
    del order
    return pruned


def account_domain(aid: Optional[str]) -> str:
    """从账号池配置读取该账号绑定的专属域名。"""
    if not aid:
        return ""
    for a in load_pool():
        if a.get("id") == aid:
            return (a.get("domain") or "").strip()
    return ""


# --------------------------- 调用 CLI ---------------------------

def child_env(account: Optional[str] = None, proxy_url: str = "") -> dict:
    e = dict(os.environ)
    e["HOME"] = str(account_home(account))
    dom = account_domain(account) if account else ""
    dom = dom or DEFAULT_DOMAIN
    if dom:
        e["ZLIB_DOMAIN"] = dom
    e["ZLIB_DOWNLOAD_DIR"] = str(DL_DIR)
    # 代理池启用时注入；禁用时保持原环境不动
    if proxy_url:
        e.update(_proxy_env(proxy_url))
    return e


async def run(args, timeout: float = 90.0, account: Optional[str] = None,
              proxy_url: str = ""):
    """跑一条 zlib 命令，返回 (code, stdout, stderr)。account 决定用哪套 HOME。"""
    h = account_home(account)
    try:
        h.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    proc = await asyncio.create_subprocess_exec(
        *ZLIB_BIN, *args,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=child_env(account, proxy_url),
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return 124, "", "timeout"
    return proc.returncode or 0, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def _clash_cfg() -> dict:
    return (load_proxies().get("clash") or {})


def _clash_headers(secret: str) -> dict:
    h = {"Content-Type": "application/json"}
    if secret:
        h["Authorization"] = "Bearer " + secret
    return h


def _clash_get(path: str, secret: str, timeout: float = 8.0):
    api = str(_clash_cfg().get("api") or "").rstrip("/")
    if not api:
        return None
    try:
        req = urllib.request.Request(api + path, headers=_clash_headers(secret))
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception:
        return None


def _clash_switch_next(group: str, secret: str) -> str:
    """把 Clash 策略组切到下一个节点，返回新节点名（失败返回空串）。"""
    if not group:
        return ""
    data = _clash_get("/proxies/" + urllib.parse.quote(group, safe=""), secret)
    if not isinstance(data, dict):
        return ""
    now = data.get("now")
    all_nodes = data.get("all") or []
    if not all_nodes:
        return ""
    try:
        idx = (all_nodes.index(now) + 1) % len(all_nodes)
    except ValueError:
        idx = 0
    target = all_nodes[idx]
    api = str(_clash_cfg().get("api") or "").rstrip("/")
    try:
        body = json.dumps({"name": target}).encode()
        req = urllib.request.Request(
            api + "/proxies/" + urllib.parse.quote(group, safe=""),
            data=body, headers=_clash_headers(secret), method="PUT")
        with urllib.request.urlopen(req, timeout=8) as r:
            r.read()
        return target
    except Exception:
        return ""


# 这些错误值得换个出口再试
_NET_RETRY_RE = re.compile(
    r"timeout|timed out|deadline|connection refused|connection reset|reset by peer|"
    r"no such host|dns|tls|handshake|eof|unreachable|network is down|"
    r"\b(429|502|503|504)\b|diamwall|too many requests",
    re.I,
)


def _is_net_failure(code: int, err: str, out: str) -> bool:
    """网络类失败？值得换出口重试一次。"""
    if code == 124:
        return True
    return bool(_NET_RETRY_RE.search((err or "") + " " + (out or "")))


async def _run_with_egress(args, timeout, account, tried_proxies=None):
    """单次执行：按代理池 / Clash 配置选择出口，返回 (used_pid, code, out, err)。"""
    cfg = load_proxies()
    if not cfg.get("enabled"):
        code, out, err = await run(args, timeout, account=account)
        return "", code, out, err

    if cfg.get("mode") == "clash":
        pu = str((cfg.get("clash") or {}).get("proxyUrl") or "").strip()
        if pu:
            code, out, err = await run(args, timeout, account=account, proxy_url=pu)
        else:
            code, out, err = await run(args, timeout, account=account)
        return "", code, out, err

    p = _pick_proxy(exclude_ids=tried_proxies)
    if not p:
        code, out, err = await run(args, timeout, account=account)
        return "", code, out, err

    url = str(p.get("url") or "")
    code, out, err = await run(args, timeout, account=account, proxy_url=url)
    _touch_proxy(p["id"], code == 0, err or out)
    return str(p.get("id") or ""), code, out, err


async def run_pooled(args, timeout: float = 90.0, prefer: Optional[str] = None):
    """带故障转移的执行：账号失败换号，网络失败换出口。"""
    accts = pool_accounts()
    if not accts:
        _, code, out, err = await _run_with_egress(args, timeout, None)
        return None, code, out, err

    last = (None, 1, "", "no account tried")
    broke = False
    for a in _order(accts, prefer):
        aid = a["id"]
        tried_proxies = []
        proxy_rounds = 0
        egress_switched = False

        while True:
            used_pid, code, out, err = await _run_with_egress(args, timeout, aid, tried_proxies)
            if code == 0:
                _touch(aid, True)
                return aid, code, out, err

            # 网络类失败：先换代理（最多 2 个），失败再考虑 Clash 切节点（1 次）
            if not egress_switched and _is_net_failure(code, err, out):
                cfg = load_proxies()
                if cfg.get("enabled") and cfg.get("mode") == "pool":
                    pool = _enabled_proxies(cfg)
                    if len(pool) > 1 and proxy_rounds < 2:
                        # 精确排除刚刚用过的那个出口
                        if used_pid and used_pid not in tried_proxies:
                            tried_proxies.append(used_pid)
                        if len(tried_proxies) >= len(pool):
                            break   # 出口都试过了，别再转
                        proxy_rounds += 1
                        print("[zweb] net fail, switching proxy (%d)" % proxy_rounds, flush=True)
                        continue
                elif cfg.get("enabled") and cfg.get("mode") == "clash":
                    clash = cfg.get("clash") or {}
                    if clash.get("enabled") and clash.get("api") and clash.get("group"):
                        node = await asyncio.to_thread(
                            _clash_switch_next, clash.get("group"), clash.get("secret") or "")
                        if node:
                            print("[zweb] clash switched to " + node, flush=True)
                            egress_switched = True
                            continue
            break

        last = (aid, code, out, err)
        _touch(aid, False, err or out)

        # 坏号当场清掉，别留在池里反复拖慢搜索
        if AUTO_PRUNE:
            try:
                fresh = next((x for x in load_pool() if x.get("id") == aid), None)
                reason = _should_prune(fresh or {}, None) if fresh else ""
                if reason and _remove_account_entry(aid, reason):
                    print("[zweb] pruned " + aid + ": " + reason, flush=True)
            except Exception:
                pass

        if code != 124 and not _ROTATE_RE.search((err or "") + (out or "")):
            broke = True
            break  # 真实错误（比如书不存在），别再浪费别的账号

    if not broke and (HOME / ".config" / "zlib" / "session.json").exists():
        _, code, out, err = await _run_with_egress(args, timeout, None)
        if code == 0:
            return None, code, out, err
        last = (None, code, out, err)
    return last


def parse_json(text: str) -> Any:
    t = text.strip()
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


# --------------------------- 域名体检 ---------------------------

UA_BROWSER = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
UA_CLI = "Go-http-client/2.0"

VERDICTS = {
    "eapi": ("可用", "真 Z-Library EAPI 接口，网关能直接用"),
    "cloudflare": ("Cloudflare 盾", "人机验证页，CLI 过不去，要导入浏览器过盾后的 cookie"),
    "diamwall": ("DiamWall 拦截", "只放行浏览器，命令行请求会被 307 循环踢走"),
    "blocked": ("连不上", "TLS 重置或超时，基本是被墙"),
    "navsite": ("导航站/非本体", "返回网页而非 EAPI，填进来搜不了书"),
    "notfound": ("路径不存在", "域名活着但没有 EAPI 接口"),
    "unknown": ("未知", "响应不符合任何已知模式"),
}


def _http_get(url: str, ua: str, timeout: float = 12.0, maxbytes: int = 16384):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
            return r.status, dict(r.headers), r.read(maxbytes), ""
    except urllib.error.HTTPError as e:
        body = b""
        try:
            body = e.read(maxbytes)
        except Exception:
            pass
        return e.code, dict(e.headers), body, ""
    except Exception as exc:
        return None, {}, b"", str(exc)[:200]


def classify(status, headers, body, error) -> str:
    """归类一次探测响应。顺序：协议层 -> 盾 -> 内容。"""
    if status is None:
        return "blocked"
    srv = (str(headers.get("Server", "")) + " " + str(headers.get("server", ""))).lower()
    full = body.decode("utf-8", "replace")
    head = full[:600]

    if "diamwall" in srv:
        return "diamwall"

    cf_ray = headers.get("cf-ray") or headers.get("CF-RAY")
    if "cloudflare" in srv or cf_ray:
        if status in (403, 429, 503) or "just a moment" in head.lower() or "cf_chl" in head:
            return "cloudflare"

    stripped = full.strip()
    if stripped.startswith("{"):
        try:
            parsed = json.loads(stripped)
            if isinstance(parsed, dict):
                return "eapi"
        except Exception:
            pass
        ct = (str(headers.get("Content-Type", "")) + " " + str(headers.get("content-type", ""))).lower()
        if status == 200 and "json" in ct:
            return "eapi"

    if status == 404:
        return "notfound"
    low = head.lower()
    if status == 200 and ("<html" in low or "<!doctype" in low):
        return "navsite"
    if status in (401, 403):
        return "cloudflare" if (cf_ray or "cloudflare" in srv) else "navsite"
    return "unknown"


_FAKE_IP_NET = ipaddress.ip_network("198.18.0.0/15")


def probe_domain(domain: str) -> dict:
    """判断一个域名到底是不是能用的 Z-Library 入口。"""
    d = (domain or "").strip().rstrip("/")
    if not d:
        return {"domain": "", "verdict": "unknown", "ok": False, "label": "未知",
                "advice": "", "detail": "域名是空的", "checks": []}
    if not d.startswith(("http://", "https://")):
        d = "https://" + d
    host = re.sub(r"^https?://", "", d).split("/")[0].split(":")[0]

    out = {"domain": d, "host": host, "ok": False, "checks": []}

    try:
        ip = socket.gethostbyname(host)
        ip_obj = ipaddress.ip_address(ip)
        if ip_obj in _FAKE_IP_NET:
            out["checks"].append({"step": "dns", "ok": True, "detail": ip})
            out["fakeIp"] = True
            out["checks"].append({
                "step": "dns",
                "ok": True,
                "detail": "fake-IP（" + ip + "）：本机 DNS 被代理软件接管，结果代表代理出口，不是直连",
            })
        elif (ip_obj.is_loopback or ip_obj.is_private or ip_obj.is_link_local
              or ip_obj.is_multicast or ip_obj.is_unspecified or ip_obj.is_reserved):
            msg = "拒绝探测内网/本机地址：" + ip
            out["checks"].append({"step": "dns", "ok": False, "detail": msg})
            out.update({"verdict": "blocked", "label": "连不上",
                        "advice": "只允许探测公网域名", "detail": msg, "ok": False})
            return out
        else:
            out["checks"].append({"step": "dns", "ok": True, "detail": ip})
    except Exception as exc:
        out["checks"].append({"step": "dns", "ok": False, "detail": str(exc)[:120]})
        out.update({"verdict": "blocked", "label": "连不上",
                    "advice": VERDICTS["blocked"][1],
                    "detail": "DNS 解析失败：" + str(exc)[:120]})
        return out

    st, hd, body, err = _http_get(d + "/", UA_BROWSER)
    home_v = classify(st, hd, body, err)
    out["checks"].append({"step": "home", "ok": st is not None, "status": st,
                          "verdict": home_v, "server": str(hd.get("Server", "")), "error": err})

    st2, hd2, body2, err2 = _http_get(d + "/eapi/info/domains", UA_CLI)
    api_v = classify(st2, hd2, body2, err2)
    out["checks"].append({"step": "eapi", "ok": api_v == "eapi", "status": st2,
                          "verdict": api_v, "server": str(hd2.get("Server", "")), "error": err2})

    verdict = api_v if api_v != "unknown" else home_v
    label, advice = VERDICTS.get(verdict, VERDICTS["unknown"])
    out.update({"verdict": verdict, "label": label, "advice": advice,
                "ok": verdict == "eapi"})

    detail = {
        "cloudflare": "Cloudflare 人机验证挡住命令行。解法：浏览器过盾后导出 cookie（含 cf_clearance）导入网关。",
        "diamwall": "DiamWall 只放行浏览器。换域名，或给 CLI 配 ZLIB_PROXY 换出口。",
        "navsite": "这是导航/展示页，不是 Z-Library 本体，没有 /eapi 接口。从它页面里挑真域名来试。",
        "blocked": "连不上（TLS 重置/超时），换域名或配代理。",
        "eapi": "EAPI 正常，可以直接登录。",
        "notfound": "域名活着但这个路径没接口，试试根路径或换域名。",
    }.get(verdict, (out["checks"][-1].get("error") or "")[:200])
    if out.get("fakeIp"):
        detail += "（注意：本机 DNS 走了代理 fake-IP，这是在代理链路上探到的结果）"
    out["detail"] = detail
    return out


class SearchReq(BaseModel):
    query: str
    page: int = 1
    count: int = 20
    ext: list = []
    account: str = ""


class LoginReq(BaseModel):
    domain: str = ""
    cookies: str = ""
    account: str = ""


class DownloadReq(BaseModel):
    id: str
    account: str = ""
    mode: str = "ingest"


class LocalFileRemoveReq(BaseModel):
    name: str


class AccountReq(BaseModel):
    id: str
    domain: str = ""
    label: str = ""
    enabled: bool = True


class QuickAddReq(BaseModel):
    """只给域名就能入池；有采集凭据时顺带自动登录。"""
    domain: str
    id: str = ""
    label: str = ""
    tryProvision: bool = True
    allowFallbackCreds: bool = True   # 无本域凭据时，跨域名复用采集库里的 cookie 试登


# --------------------------- 状态 ---------------------------

async def _probe(acct: dict):
    aid = acct["id"]
    pu = _active_proxy_url()
    if pu:
        code, out, err = await run(["profile", "--json"], timeout=40, account=aid, proxy_url=pu)
    else:
        code, out, err = await run(["profile", "--json"], timeout=40, account=aid)
    info = parse_json(out) if code == 0 else None
    session = account_home(aid) / ".config" / "zlib" / "session.json"
    return {
        "id": aid,
        "domain": acct.get("domain", ""),
        "label": acct.get("label", ""),
        "enabled": acct.get("enabled", True),
        "ok": info is not None,
        "profile": info,
        "hasSession": session.exists(),
        "lastUsed": acct.get("lastUsed"),
        "lastOk": acct.get("lastOk"),
        "lastError": acct.get("lastError", ""),
        "error": "" if info is not None else (err or out)[-200:],
    }


@app.get("/healthz")
async def healthz():
    return {"ok": True}


@app.get("/api/status", dependencies=[Depends(auth)])
async def status():
    code, out, err = await run(["version"], timeout=20)
    version = (out or err).strip().splitlines()[0] if (out or err).strip() else "unknown"

    accts = pool_accounts(include_disabled=True)
    enabled_accts = [a for a in accts if a.get("enabled", True)]
    with_session = sum(
        1 for a in enabled_accts
        if (account_home(a["id"]) / ".config" / "zlib" / "session.json").exists()
    )
    logged = False
    profile = None
    if accts:
        logged = with_session > 0
    else:
        code2, out2, _ = await run(["profile", "--json"], timeout=40)
        if code2 == 0:
            profile = parse_json(out2)
            logged = profile is not None

    session = HOME / ".config" / "zlib" / "session.json"
    return {
        "version": version,
        "loggedIn": logged,
        "profile": profile,
        "domain": DEFAULT_DOMAIN,
        "downloadDir": str(DL_DIR),
        "sessionFile": session.exists(),
        "pool": {"total": len(accts), "enabled": len(enabled_accts), "withSession": with_session},
        "jobs": len(JOBS),
    }


@app.get("/api/pool", dependencies=[Depends(auth)])
async def pool_list():
    accts = pool_accounts(include_disabled=True)
    if not accts:
        return {"accounts": [], "pruned": [], "note": "池是空的，走单账号模式"}
    res = await asyncio.gather(*[_probe(a) for a in accts], return_exceptions=True)
    probes = []
    for a, r in zip(accts, res):
        if isinstance(r, Exception):
            probes.append({"id": a["id"], "ok": False,
                           "hasSession": False, "error": str(r)[:200]})
        else:
            probes.append(r)

    # 探测同时把结果记进 failCount，供清理判断用
    by_id = {a.get("id"): a for a in accts}
    for p in probes:
        aid = p.get("id")
        if not aid:
            continue
        src = by_id.get(aid) or {}
        if p.get("ok"):
            _touch(aid, True)
        elif _AUTH_DEAD_RE.search(str(p.get("error") or "")) or not p.get("hasSession"):
            _touch(aid, False, str(p.get("error") or "未登录"))
        else:
            _touch(aid, False, str(p.get("error") or "探测失败"))

    pruned = []
    if AUTO_PRUNE:
        pruned = _prune_pool_sync(probes, ignore_grace=False)
        gone = {x["id"] for x in pruned}
        probes = [p for p in probes if p.get("id") not in gone]
        # 清理后重新读一次，配额状态以最新为准
        for p in probes:
            src = by_id.get(p.get("id"))
            if src:
                p["failCount"] = int(src.get("failCount") or 0)

    return {"accounts": probes, "pruned": pruned}


@app.post("/api/pool/prune", dependencies=[Depends(auth)])
async def pool_prune():
    """手动清理：探测全部账号，立即清掉失效/未登录/0 配额的号。"""
    accts = pool_accounts(include_disabled=True)
    if not accts:
        return {"ok": True, "pruned": [], "remaining": 0}
    res = await asyncio.gather(*[_probe(a) for a in accts], return_exceptions=True)
    probes = []
    for a, r in zip(accts, res):
        if isinstance(r, Exception):
            probes.append({"id": a["id"], "ok": False, "hasSession": False,
                           "error": str(r)[:200]})
        else:
            probes.append(r)

    pruned = _prune_pool_sync(probes, ignore_grace=True)
    return {"ok": True, "pruned": pruned, "remaining": len(load_pool())}


@app.post("/api/pool/account", dependencies=[Depends(auth)])
async def pool_add(req: AccountReq):
    aid = _safe_id(req.id)
    accts = load_pool()
    for a in accts:
        if a["id"] == aid:
            a.update({"domain": req.domain.strip(), "label": req.label.strip(),
                      "enabled": req.enabled})
            break
    else:
        accts.append({"id": aid, "domain": req.domain.strip(), "label": req.label.strip(),
                      "enabled": req.enabled, "addedAt": time.time()})
    save_pool(accts)
    account_home(aid).mkdir(parents=True, exist_ok=True)
    return {"ok": True, "account": aid, "home": str(account_home(aid)), "total": len(accts)}


@app.post("/api/pool/remove", dependencies=[Depends(auth)])
async def pool_remove(req: AccountReq):
    aid = _safe_id(req.id)
    accts = [a for a in load_pool() if a["id"] != aid]
    save_pool(accts)
    return {"ok": True, "removed": aid, "total": len(accts)}


def _normalize_domain(raw: str) -> str:
    """补协议、去尾部斜杠、校验主机名。非法抛 HTTPException(400)。"""
    d = (raw or "").strip().rstrip("/")
    if not d:
        raise HTTPException(400, "domain 不能为空")
    if not d.startswith(("http://", "https://")):
        d = "https://" + d
    host = re.sub(r"^https?://", "", d).split("/")[0].split(":")[0].lower()
    if not re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9-.]{0,251}[A-Za-z0-9])?", host) or "." not in host:
        raise HTTPException(400, "不是合法域名: " + raw[:80])
    return "https://" + host


def _auto_id(domain: str) -> str:
    host = re.sub(r"^https?://", "", domain).split("/")[0].split(":")[0].lower()
    return _safe_id(host.replace(".", "-"))


def _accounts_fallback(exclude_host: str, limit: int = 6) -> list:
    """跨域名复用：从 accounts.json 抽别家的凭据，冒充成本域名的候选。

    Z-Library 的 remix_userid/key 是账号级凭证，同一套 cookie 往往能在
    多个镜像域名上通用，所以在没有本域凭据时可以拿来试登。
    """
    f = Path(os.environ.get("ZWEB_ACCOUNTS_FILE", str(ACCOUNTS_FILE)))
    if not f.exists():
        return []
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return []

    # 已经在池里用过、或近期验证过 0 配额的 userId 不再浪费一次登录
    skip_ids = set()
    for a in load_pool():
        v = a.get("credUserId") or a.get("userId")
        if v:
            skip_ids.add(str(v))
        if a.get("zeroQuotaAt"):
            skip_ids.add(str(a.get("credUserId") or ""))

    rows = []
    for a in data.get("accounts", []):
        host = str(a.get("host", "")).lower()
        uid = str(a.get("userId") or "")
        key = str(a.get("userKey") or "")
        if not uid or not key:
            continue
        if host == (exclude_host or "").lower():
            continue          # 同域的走 _accounts_for_host
        rows.append({"host": a.get("host"), "userId": uid, "userKey": key,
                     "foundAt": int(a.get("foundAt") or 0)})

    rows.sort(key=lambda x: x["foundAt"], reverse=True)
    out, seen = [], set()
    for r in rows:
        if r["userId"] in seen or r["userId"] in skip_ids:
            continue
        seen.add(r["userId"])
        out.append({"host": exclude_host, "userId": r["userId"], "userKey": r["userKey"]})
        if len(out) >= limit:
            break
    return out


def _accounts_for_host(host: str) -> list:
    """从 accounts.json 里捞该域名的已采账号。"""
    f = Path(os.environ.get("ZWEB_ACCOUNTS_FILE", str(ACCOUNTS_FILE)))
    if not f.exists():
        return []
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return []
    out = []
    for a in data.get("accounts", []):
        if str(a.get("host", "")).lower() == host.lower() and a.get("userId") and a.get("userKey"):
            out.append({"host": a["host"], "userId": str(a["userId"]),
                        "userKey": str(a["userKey"])})
    return out


@app.post("/api/pool/quick-add", dependencies=[Depends(auth)])
async def pool_quick_add(req: QuickAddReq):
    """一键入池：只填域名，自动生成 ID；有采集凭据就顺手 mirrors add + 登录。"""
    dom = _normalize_domain(req.domain)
    host = re.sub(r"^https?://", "", dom).split("/")[0].split(":")[0]
    aid = _safe_id(req.id) if req.id.strip() else _auto_id(dom)

    _register_pool_account({"id": aid, "domain": dom,
                            "label": req.label.strip() or ("harvest:" + host),
                            "enabled": True})

    provisioned = False
    has_session = False
    note = ""
    cred_source = ""
    tried = 0

    if req.tryProvision:
        matched = _accounts_for_host(host)
        cred_source = ""
        tried = 0
        if matched:
            cred_source = "host"
            tried = len(matched)
        elif req.allowFallbackCreds:
            # 没有本域凭据 —— 从采集库里借别家的 cookie 试一遍
            matched = _accounts_fallback(host, limit=5)
            if matched:
                cred_source = "fallback"
                tried = len(matched)

        if not matched:
            note = ("accounts.json 里还没有可用于 " + host + " 的账号凭据，"
                    "先采集一轮或手动导入 Cookie")
        else:
            try:
                import harvest as H
                done, failed = await asyncio.to_thread(
                    H.provision_pool,
                    {"ok": [dom], "accounts": matched},
                    ACCOUNTS_DIR, 3, None, _register_pool_account, {host: aid})
                provisioned = bool(done)
                if provisioned:
                    # 记住凭据来源，方便前端展示与后续排查
                    accts_now = load_pool()
                    for a in accts_now:
                        if a.get("id") == aid:
                            a["credSource"] = cred_source
                            a["credTried"] = tried
                            break
                    save_pool(accts_now)
                else:
                    reason = (failed[0]["reason"] if failed else "自动登录没成功")
                    if cred_source == "fallback":
                        note = ("已尝试 %d 个通用采集凭据均未登录成功，"
                                "请手动导入 %s 的 Cookie" % (tried, host))
                    else:
                        note = reason[:160]
            except Exception as exc:
                note = "自动登录异常: " + str(exc)[:120]

    session_file = account_home(aid) / ".config" / "zlib" / "session.json"
    has_session = session_file.exists()

    return {
        "ok": True,
        "account": aid,
        "domain": dom,
        "provisioned": provisioned,
        "hasSession": has_session,
        "credSource": cred_source,
        "credTried": tried,
        "total": len(load_pool()),
        "note": note,
    }


class ProxyCfgReq(BaseModel):
    enabled: bool = False
    mode: str = "pool"
    clash: dict = {}


class ProxyAddReq(BaseModel):
    url: str
    label: str = ""
    id: str = ""
    enabled: bool = True


class ProxyRemoveReq(BaseModel):
    id: str


class ProxyTestReq(BaseModel):
    id: str = ""


def _proxy_public_view(cfg: dict) -> dict:
    """脱敏后的配置视图：不回传任何明文密码/secret。"""
    clash = cfg.get("clash") or {}
    return {
        "enabled": bool(cfg.get("enabled")),
        "mode": cfg.get("mode") or "pool",
        "proxies": [{
            "id": p.get("id"),
            "url": _mask_proxy_url(p.get("url", "")),
            "label": p.get("label", ""),
            "enabled": bool(p.get("enabled", True)),
            "lastUsed": p.get("lastUsed", 0),
            "lastOk": p.get("lastOk", 0),
            "failCount": int(p.get("failCount") or 0),
            "latencyMs": p.get("latencyMs"),
            "lastError": (p.get("lastError") or "")[:200],
        } for p in cfg.get("proxies", [])],
        "clash": {
            "enabled": bool(clash.get("enabled")),
            "api": clash.get("api", ""),
            "hasSecret": bool(clash.get("secret")),
            "secret": "***" if clash.get("secret") else "",
            "proxyUrl": _mask_proxy_url(clash.get("proxyUrl", "")),
            "group": clash.get("group", ""),
        },
    }


@app.get("/api/proxies", dependencies=[Depends(auth)])
async def proxies_get():
    cfg = load_proxies()
    view = _proxy_public_view(cfg)
    view["activeUrl"] = _mask_proxy_url(_active_proxy_url())
    return view


@app.post("/api/proxies/config", dependencies=[Depends(auth)])
async def proxies_config(req: ProxyCfgReq):
    cfg = load_proxies()
    cfg["enabled"] = bool(req.enabled)
    if req.mode in ("pool", "clash"):
        cfg["mode"] = req.mode

    incoming = req.clash or {}
    clash = cfg.get("clash") or {}
    for k in ("api", "proxyUrl", "group"):
        if k in incoming:
            v = str(incoming.get(k) or "").strip()
            if k == "proxyUrl" and v and not _valid_proxy_url(v):
                raise HTTPException(400, "代理出口协议必须是 http/https/socks5/socks5h")
            clash[k] = v
    if "enabled" in incoming:
        clash["enabled"] = bool(incoming.get("enabled"))
    # secret 传空表示不改
    if "secret" in incoming and str(incoming.get("secret") or "").strip():
        clash["secret"] = str(incoming["secret"]).strip()
    cfg["clash"] = clash
    save_proxies(cfg)
    return {"ok": True, **_proxy_public_view(cfg)}


@app.post("/api/proxies/add", dependencies=[Depends(auth)])
async def proxies_add(req: ProxyAddReq):
    url = (req.url or "").strip()
    if not _valid_proxy_url(url):
        raise HTTPException(400, "代理地址必须以 http:// https:// socks5:// socks5h:// 开头")
    cfg = load_proxies()
    pid = _safe_id(req.id) if req.id.strip() else "p" + uuid.uuid4().hex[:8]
    for p in cfg.get("proxies", []):
        if p.get("id") == pid:
            p.update({"url": url, "label": req.label.strip(), "enabled": req.enabled})
            break
    else:
        cfg.setdefault("proxies", []).append({
            "id": pid, "url": url, "label": req.label.strip(),
            "enabled": req.enabled, "lastUsed": 0, "lastOk": 0,
            "failCount": 0, "lastError": "",
        })
    save_proxies(cfg)
    return {"ok": True, "id": pid, **_proxy_public_view(cfg)}


@app.post("/api/proxies/remove", dependencies=[Depends(auth)])
async def proxies_remove(req: ProxyRemoveReq):
    cfg = load_proxies()
    before = len(cfg.get("proxies", []))
    cfg["proxies"] = [p for p in cfg.get("proxies", []) if p.get("id") != req.id]
    save_proxies(cfg)
    return {"ok": True, "removed": before - len(cfg["proxies"]), **_proxy_public_view(cfg)}


def _probe_proxy(url: str, timeout: float = 8.0) -> dict:
    """用该代理测速与连通性；HTTP(S) 代理走 204 端点，SOCKS5 走 TCP 握手。"""
    import urllib.request as ur

    t0 = time.time()
    if url.lower().startswith(("socks5://", "socks5h://")):
        parsed = urllib.parse.urlparse(url)
        host = parsed.hostname
        port = parsed.port or 1080
        if not host:
            return {"ok": False, "latencyMs": None, "error": "invalid socks5 proxy host"}
        try:
            with socket.create_connection((host, port), timeout=timeout):
                pass
            return {"ok": True, "latencyMs": int((time.time() - t0) * 1000), "error": ""}
        except Exception as exc:
            return {"ok": False, "latencyMs": None, "error": str(exc)[:180]}

    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    opener = ur.build_opener(
        ur.ProxyHandler({"http": url, "https": url}),
        ur.HTTPSHandler(context=ctx),
    )
    try:
        req = ur.Request("https://www.gstatic.com/generate_204",
                         headers={"User-Agent": UA_BROWSER})
        with opener.open(req, timeout=timeout) as r:
            r.read(64)
        return {"ok": True, "latencyMs": int((time.time() - t0) * 1000), "error": ""}
    except urllib.error.HTTPError as exc:
        if exc.code < 500:
            return {"ok": True, "latencyMs": int((time.time() - t0) * 1000), "error": ""}
        return {"ok": False, "latencyMs": None, "error": str(exc)[:180]}
    except Exception as exc:
        return {"ok": False, "latencyMs": None, "error": str(exc)[:180]}


@app.post("/api/proxies/test", dependencies=[Depends(auth)])
async def proxies_test(req: ProxyTestReq):
    cfg = load_proxies()
    targets = []
    if req.id:
        targets = [p for p in cfg.get("proxies", []) if p.get("id") == req.id]
    else:
        targets = _enabled_proxies(cfg)
    if not targets:
        return {"ok": False, "results": [], "note": "没有可测试的代理"}

    results = []
    for p in targets:
        r = await asyncio.to_thread(_probe_proxy, str(p.get("url") or ""))
        _touch_proxy(p["id"], bool(r.get("ok")), r.get("error", ""), r.get("latencyMs"))
        results.append({"id": p.get("id"), "url": _mask_proxy_url(p.get("url", "")), **r})
    return {"ok": any(x.get("ok") for x in results), "results": results}


@app.get("/api/proxies/clash-groups", dependencies=[Depends(auth)])
async def proxies_clash_groups():
    cfg = load_proxies()
    clash = cfg.get("clash") or {}
    api = str(clash.get("api") or "").rstrip("/")
    if not api:
        return {"ok": False, "error": "还没填 Clash Controller API", "groups": []}
    data = await asyncio.to_thread(_clash_get, "/proxies", clash.get("secret") or "")
    if not isinstance(data, dict):
        return {"ok": False, "error": "连不上 Clash 控制器（检查地址/Secret）", "groups": []}
    groups = []
    for name, v in (data.get("proxies") or {}).items():
        if isinstance(v, dict) and v.get("type") in ("Selector", "URLTest", "Fallback", "LoadBalance"):
            groups.append({"name": name, "type": v.get("type"),
                           "now": v.get("now"), "count": len(v.get("all") or [])})
    groups.sort(key=lambda x: x["name"])
    return {"ok": True, "groups": groups}


@app.get("/api/doctor", dependencies=[Depends(auth)])
async def doctor():
    code, out, err = await run(["doctor"], timeout=150)
    text = (out + "\n" + err).strip()
    urls = sorted(set(re.findall(r"https?://[a-z0-9.\-]+\.[a-z]{2,}", text.lower())))
    return {"code": code, "raw": text[-5000:], "domains": urls}


class ProbeReq(BaseModel):
    domain: str


# 采集结果存放位置：容器里默认 /data/domains.json；宿主/测试用 ZWEB_DOMAINS_FILE 覆盖
DOMAINS_FILE = Path(os.environ.get("ZWEB_DOMAINS_FILE", str(HOME.parent / "domains.json")))


@app.get("/api/domains", dependencies=[Depends(auth)])
async def domains():
    """返回采集器存下来的域名清单（最近一次 + 历史）。"""
    f = DOMAINS_FILE
    if not f.exists():
        return {"latest": None, "history": [], "ok": [], "note": "还没采集过，跑 scripts\\harvest.ps1"}
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"latest": None, "history": [], "ok": [], "error": str(exc)[:200]}
    latest = data.get("latest") or {}
    finished = latest.get("finishedAt")
    # 给每条体检结果补时间戳：条目自带的优先，否则回退到本轮采集完成时间。
    # 只在响应里补，不改磁盘上的原文件。
    checked = []
    for c in latest.get("checked", []) or []:
        if isinstance(c, dict):
            item = dict(c)
            item["checkedAt"] = c.get("checkedAt") or finished
            checked.append(item)
        else:
            checked.append(c)
    return {
        "latest": latest,
        "ok": latest.get("ok", []),
        "checked": checked,
        "entries": latest.get("entries", {}),
        "finishedAt": finished,
        "historyCount": len(data.get("history", [])),
    }


ACCOUNTS_FILE = Path(os.environ.get("ZWEB_ACCOUNTS_FILE", str(HOME.parent / "accounts.json")))


def _mask_key(k: str) -> str:
    if not k:
        return ""
    if len(k) <= 8:
        return "***"
    return k[:4] + "***" + k[-4:]


def _register_pool_account(payload: dict) -> None:
    aid = _safe_id(str(payload.get("id", "")))
    accts = load_pool()
    entry = {
        "id": aid,
        "domain": str(payload.get("domain", "")).strip(),
        "label": str(payload.get("label", "")).strip(),
        "enabled": bool(payload.get("enabled", True)),
    }
    for a in accts:
        if a["id"] == aid:
            a.update(entry)
            break
    else:
        entry["addedAt"] = time.time()
        accts.append(entry)
    save_pool(accts)
    account_home(aid).mkdir(parents=True, exist_ok=True)


def _feed_pool_local(res: dict) -> list:
    ok_hosts = {re.sub(r"^https?://", "", d) for d in res.get("ok", [])}
    accts = load_pool()
    by_id = {a["id"]: a for a in accts}
    fed = []
    for host in res.get("entries", {}):
        if host not in ok_hosts:
            continue
        aid = _safe_id(re.sub(r"[^A-Za-z0-9_\-]", "-", host)[:30])
        entry = {"id": aid, "domain": "https://" + host,
                 "label": "harvest:" + host, "enabled": True}
        if aid in by_id:
            by_id[aid].update(entry)
        else:
            entry["addedAt"] = time.time()
            accts.append(entry)
            by_id[aid] = entry
        account_home(aid).mkdir(parents=True, exist_ok=True)
        fed.append(aid)
    if fed:
        save_pool(accts)
    return fed


@app.get("/api/accounts", dependencies=[Depends(auth)])
async def accounts_store():
    """采集到的账号库（按入口域名分组，含配额未知状态）。"""
    f = Path(os.environ.get("ZWEB_ACCOUNTS_FILE", str(ACCOUNTS_FILE)))
    if not f.exists():
        return {"count": 0, "hosts": {}, "note": "还没采集过账号"}
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"count": 0, "hosts": {}, "error": str(exc)[:200]}
    hosts = {}
    for a in data.get("accounts", []):
        hosts.setdefault(a.get("host", "?"), []).append(a)
    return {
        "count": data.get("count", len(data.get("accounts", []))),
        "hosts": {
            h: {
                "count": len(v),
                "sample": [{**a, "userKey": _mask_key(str(a.get("userKey") or ""))} for a in v[:3]],
            }
            for h, v in hosts.items()
        },
    }


@app.post("/api/harvest", dependencies=[Depends(auth)])
async def trigger_harvest(req: dict = None):
    """在服务端跑一次采集（后台线程，不阻塞请求）。

    直接调用 zweb.harvest 模块，不依赖外部脚本路径，容器里也能用。
    """
    req = req or {}
    n = int(req.get("count", 20) or 20)
    n = max(1, min(n, 200))
    workers = int(req.get("workers", 4) or 4)
    workers = max(1, min(workers, 16))
    if HARVEST_STATE.get("running"):
        return {"ok": False, "error": "上一轮还没跑完",
                "since": HARVEST_STATE.get("since")}

    HARVEST_STATE.pop("error", None)
    HARVEST_STATE.update({"running": True, "since": int(time.time()), "count": n})

    async def _run():
        try:
            import harvest as H
            res = await asyncio.to_thread(H.harvest, n, workers, probe_domain)
            info = await asyncio.to_thread(H.save, res)
            # 关键一环：不只是建空池条目，还要 mirrors add + cookie 登录，
            # 否则池里显示 "not logged in"，搜不了书
            done, failed = await asyncio.to_thread(
                H.provision_pool, res, ACCOUNTS_DIR, 3, None, _register_pool_account)
            fed = [d["id"] for d in done]

            # 采完顺手清一遍：采集临时号异常或配额见底就别留着了
            pruned = []
            if AUTO_PRUNE:
                try:
                    live = pool_accounts(include_disabled=True)
                    pr = await asyncio.gather(*[_probe(a) for a in live],
                                              return_exceptions=True)
                    probes = []
                    for a, x in zip(live, pr):
                        if isinstance(x, Exception):
                            probes.append({"id": a["id"], "ok": False,
                                           "hasSession": False, "error": str(x)[:200]})
                        else:
                            probes.append(x)
                    pruned = _prune_pool_sync(probes, ignore_grace=True)
                except Exception as exc:
                    print("[zweb] harvest prune failed: " + str(exc)[:200], flush=True)

            HARVEST_STATE.pop("error", None)
            HARVEST_STATE.update({"running": False, "lastAt": int(time.time()),
                                  "accounts": res["accountCount"],
                                  "yieldRate": res["yieldRate"],
                                  "ok": res["ok"], "store": info, "fed": fed,
                                  "provisionFailed": failed, "pruned": pruned})
            HARVEST_LOG.append({"at": int(time.time()), "code": 0,
                                "ok": res["ok"], "accounts": res["accountCount"],
                                "fed": fed, "failed": len(failed),
                                "pruned": len(pruned)})
        except Exception as exc:
            HARVEST_STATE.update({"running": False, "error": str(exc)[:300]})
            HARVEST_LOG.append({"at": int(time.time()), "code": 1,
                                "error": str(exc)[:300]})
        del HARVEST_LOG[:-20]

    t = asyncio.create_task(_run())
    _TASKS.add(t)
    t.add_done_callback(_TASKS.discard)
    return {"ok": True, "started": True, "count": n, "workers": workers,
            "poll": "/api/harvest-state"}


HARVEST_LOG: list = []
HARVEST_STATE: dict = {"running": False}


@app.get("/api/harvest-state", dependencies=[Depends(auth)])
async def harvest_state():
    """采集进度/结果 + 最近几轮日志。"""
    return {"state": HARVEST_STATE, "runs": HARVEST_LOG[-10:]}


@app.get("/api/harvest-log", dependencies=[Depends(auth)])
async def harvest_log():
    return {"runs": HARVEST_LOG[-10:]}


@app.post("/api/probe", dependencies=[Depends(auth)])
async def probe(req: ProbeReq):
    """填域名之前先体检：是不是真 EAPI、还是 CF 盾/导航站/被墙。"""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, probe_domain, req.domain)


@app.post("/api/probe-pool", dependencies=[Depends(auth)])
async def probe_pool():
    """把池里所有账号的域名一起体检。"""
    accts = pool_accounts(include_disabled=True)
    if not accts:
        return {"results": []}
    loop = asyncio.get_event_loop()
    tasks = []
    for a in accts:
        dom = a.get("domain") or account_domain(a["id"])
        tasks.append(loop.run_in_executor(None, probe_domain, dom))
    res = await asyncio.gather(*tasks, return_exceptions=True)
    out = []
    for a, r in zip(accts, res):
        if isinstance(r, Exception):
            out.append({"id": a["id"], "verdict": "unknown", "ok": False,
                        "detail": str(r)[:200]})
        else:
            r["id"] = a["id"]
            r["accountDomain"] = a.get("domain", "")
            out.append(r)
    return {"results": out}


@app.post("/api/login", dependencies=[Depends(auth)])
async def login(req: LoginReq):
    args = ["login"]
    aid = _safe_id(req.account) if req.account.strip() else None
    domain = req.domain.strip() or (account_domain(aid) if aid else "")
    if domain:
        args += ["--domain", domain]
    cookie_path = None
    if req.cookies.strip():
        with tempfile.NamedTemporaryFile(
            delete=False, suffix=".txt", mode="w", encoding="utf-8"
        ) as tf:
            tf.write(req.cookies)
            cookie_path = tf.name
        try:
            os.chmod(cookie_path, 0o600)
        except OSError:
            pass
        args += ["--cookies", cookie_path]
    try:
        code, out, err = await run(args, timeout=150, account=aid)
    finally:
        if cookie_path:
            try:
                os.unlink(cookie_path)
            except OSError:
                pass
    if aid:
        _touch(aid, code == 0, err or out)
    return {"code": code, "out": out[-3000:], "err": err[-3000:], "account": aid or ""}


# --------------------------- 搜索 ---------------------------

@app.post("/api/search", dependencies=[Depends(auth)])
async def search(req: SearchReq):
    q = req.query.strip().lstrip("-").strip()
    if not q:
        raise HTTPException(400, "empty query")
    args = ["search", q, "--json", "--count", str(max(1, min(req.count, 50)))]
    if req.page > 1:
        args += ["--page", str(req.page)]
    for e in (req.ext or [])[:6]:
        if e:
            args += ["--ext", e]
    aid, code, out, err = await run_pooled(args, timeout=150,
                                           prefer=req.account.strip() or None)
    data = parse_json(out)
    if data is None:
        return JSONResponse(status_code=200, content={
            "ok": False, "code": code, "account": aid or "",
            "raw": (out + err)[-3000:], "results": []})

    # CLI 实际返回 {"books":[{id,hash,name,authors,extension,size,...}]}
    # 也可能给 results / 直接把数组铺在顶层，这里统一成前端好用的形状
    if isinstance(data, dict):
        items = data.get("books") or data.get("results") or []
        total = data.get("total") or data.get("totalBooks")
    else:
        items, total = data, None

    norm = []
    for b in items or []:
        if not isinstance(b, dict):
            continue
        authors = b.get("authors") or b.get("author") or []
        if isinstance(authors, str):
            authors = [authors]
        norm.append({
            "id": b.get("id") or (str(b.get("book_id", "")) + ":" + str(b.get("hash", ""))),
            "hash": b.get("hash"),
            "title": b.get("name") or b.get("title"),
            "authors": authors,
            "author": ", ".join(authors) if authors else "",
            "year": b.get("year"),
            "extension": (b.get("extension") or b.get("format") or "").lower(),
            "size": b.get("filesize") or b.get("size"),
            "language": b.get("language"),
            "isbn": b.get("isbn"),
            "publisher": b.get("publisher"),
            "rating": b.get("rating"),
            "cover": b.get("cover"),
            "downloaded": b.get("downloaded"),
        })

    return {"ok": True, "code": code, "account": aid or "",
            "results": norm, "total": total,
            "stderr": (err or "")[-800:]}


# --------------------------- 下载 ---------------------------

def _prune_jobs(limit: int = 200) -> None:
    if len(JOBS) <= limit:
        return
    finished = sorted(
        (j for j in JOBS.values() if j.get("status") in ("done", "error")),
        key=lambda j: j.get("startedAt", 0),
    )
    for j in finished:
        if len(JOBS) <= limit:
            return
        JOBS.pop(j["id"], None)
    if len(JOBS) > limit:
        rest = sorted(JOBS.values(), key=lambda j: j.get("startedAt", 0))
        for j in rest:
            if len(JOBS) <= limit:
                return
            JOBS.pop(j["id"], None)


def _prune_local_files(limit: int = 50) -> None:
    if not LOCAL_DL_DIR.exists():
        return
    entries = []
    for p in LOCAL_DL_DIR.iterdir():
        try:
            st = p.stat()
        except FileNotFoundError:
            continue
        if stat.S_ISREG(st.st_mode):
            entries.append((st.st_mtime, p))
    if len(entries) <= limit:
        return
    entries.sort(key=lambda x: x[0], reverse=True)
    for _, old_p in entries[limit:]:
        try:
            old_p.unlink()
        except OSError:
            pass


def _resolve_safe_file(base_dir: Path, name: str) -> Path:
    if (not name or "/" in name or "\\" in name or "\x00" in name
            or name in (".", "..") or os.path.basename(name) != name):
        raise HTTPException(400, "invalid filename")
    base_resolved = base_dir.resolve()
    target = (base_resolved / name).resolve()
    if target.parent != base_resolved or target.name != name:
        raise HTTPException(400, "invalid filename")
    if not target.is_file():
        raise HTTPException(404, "file not found")
    return target


def _safe_download_response(base_dir: Path, name: str) -> FileResponse:
    target = _resolve_safe_file(base_dir, name)
    ascii_name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or ("ebook" + Path(name).suffix)
    utf8_quoted = urllib.parse.quote(name, safe="")
    cd = f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'{utf8_quoted}'
    return FileResponse(
        str(target),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": cd,
            "Cache-Control": "no-store",
        },
    )


def _pick_downloaded_file(target_dir: Path, reported_path: Optional[str], before_names: set) -> Optional[Path]:
    if reported_path:
        rp = Path(reported_path)
        for cand in (rp, target_dir / rp.name):
            try:
                if cand.is_file() and cand.resolve().parent == target_dir.resolve():
                    return cand.resolve()
            except OSError:
                pass
    if target_dir.exists():
        new_files = []
        all_files = []
        for p in target_dir.iterdir():
            try:
                st = p.stat()
            except FileNotFoundError:
                continue
            if stat.S_ISREG(st.st_mode):
                all_files.append((st.st_mtime, p))
                if p.name not in before_names:
                    new_files.append((st.st_mtime, p))
        pool_files = new_files or all_files
        if pool_files:
            pool_files.sort(key=lambda x: x[0], reverse=True)
            return pool_files[0][1].resolve()
    return None


async def _download(job_id: str, ref: str, prefer: Optional[str], mode: str = "ingest"):
    job = JOBS[job_id]
    job["status"] = "running"
    job["mode"] = mode
    target_dir = LOCAL_DL_DIR if mode in ("local", "both") else DL_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    before_names = set()
    try:
        before_names = {p.name for p in target_dir.iterdir() if p.is_file()}
    except OSError:
        pass
    aid, code, out, err = await run_pooled(
        ["download", ref, "--json", "--dir", str(target_dir)], timeout=1800, prefer=prefer)
    job["account"] = aid or ""
    data = parse_json(out)
    if code == 0 and isinstance(data, dict):
        reported = data.get("path")
        saved = _pick_downloaded_file(target_dir, reported, before_names)
        fname = saved.name if saved else (Path(reported).name if reported else "")
        dl_url = ""
        if fname:
            prefix = "/api/local-files/" if mode in ("local", "both") else "/api/files/"
            dl_url = prefix + urllib.parse.quote(fname, safe="")
        if mode == "both" and saved and saved.is_file():
            DL_DIR.mkdir(parents=True, exist_ok=True)
            ingest_dest = DL_DIR / saved.name
            ingest_tmp = DL_DIR / (".tmp_" + uuid.uuid4().hex[:8] + "_" + saved.name)
            try:
                shutil.copyfile(str(saved), str(ingest_tmp))
                ingest_tmp.replace(ingest_dest)
            finally:
                if ingest_tmp.exists():
                    try:
                        ingest_tmp.unlink()
                    except OSError:
                        pass
        if mode in ("local", "both"):
            _prune_local_files()
        job.update(
            status="done",
            name=data.get("name"),
            path=str(saved) if saved else reported,
            fileName=fname,
            downloadUrl=dl_url,
            ingested=(mode in ("ingest", "both")),
            size=data.get("size") or (saved.stat().st_size if saved and saved.is_file() else None),
            isbn=data.get("isbn"),
        )
    else:
        job.update(status="error", error=(err or out)[-1500:])
    job["endedAt"] = time.time()


@app.post("/api/download", dependencies=[Depends(auth)])
async def download(req: DownloadReq):
    ref = req.id.strip()
    if not ref:
        raise HTTPException(400, "missing id")
    if ref.startswith("-") or not re.fullmatch(r"[0-9A-Za-z:_\-]+", ref):
        raise HTTPException(400, "invalid id")
    mode = (req.mode or "ingest").strip().lower()
    if mode not in ("ingest", "local", "both"):
        raise HTTPException(400, "invalid download mode")
    DL_DIR.mkdir(parents=True, exist_ok=True)
    if mode in ("local", "both"):
        LOCAL_DL_DIR.mkdir(parents=True, exist_ok=True)
    job_id = "j" + uuid.uuid4().hex[:12]
    JOBS[job_id] = {
        "id": job_id,
        "ref": ref,
        "mode": mode,
        "status": "queued",
        "startedAt": time.time(),
    }
    _prune_jobs()
    t = asyncio.create_task(_download(job_id, ref, req.account.strip() or None, mode))
    _TASKS.add(t)
    t.add_done_callback(_TASKS.discard)
    return {"job": job_id, "mode": mode}


@app.get("/api/jobs", dependencies=[Depends(auth)])
async def jobs():
    ordered = sorted(JOBS.values(), key=lambda j: j.get("startedAt", 0), reverse=True)
    return {"jobs": ordered[:40]}


def _list_dir_files(base_dir: Path, url_prefix: str) -> list:
    if not base_dir.exists():
        return []
    entries = []
    for p in base_dir.iterdir():
        try:
            st = p.stat()
        except FileNotFoundError:
            continue
        if stat.S_ISREG(st.st_mode) and not p.name.startswith(".tmp_"):
            entries.append((st.st_mtime, st.st_size, p.name))
    entries.sort(key=lambda x: x[0], reverse=True)
    return [{
        "name": nm,
        "size": sz,
        "mtime": int(mt),
        "url": url_prefix + urllib.parse.quote(nm, safe=""),
    } for mt, sz, nm in entries[:60]]


@app.get("/api/files", dependencies=[Depends(auth)])
async def files():
    return {"files": _list_dir_files(DL_DIR, "/api/files/")}


@app.get("/api/files/{name}", dependencies=[Depends(auth)])
async def download_ingest_file(name: str):
    return _safe_download_response(DL_DIR, name)


@app.get("/api/local-files", dependencies=[Depends(auth)])
async def local_files():
    return {"files": _list_dir_files(LOCAL_DL_DIR, "/api/local-files/")}


@app.get("/api/local-files/{name}", dependencies=[Depends(auth)])
async def download_local_file(name: str):
    return _safe_download_response(LOCAL_DL_DIR, name)


@app.post("/api/local-files/remove", dependencies=[Depends(auth)])
async def remove_local_file(req: LocalFileRemoveReq):
    target = _resolve_safe_file(LOCAL_DL_DIR, (req.name or "").strip())
    target.unlink()
    return {"ok": True, "files": _list_dir_files(LOCAL_DL_DIR, "/api/local-files/")}


@app.delete("/api/local-files/{name}", dependencies=[Depends(auth)])
async def delete_local_file(name: str):
    target = _resolve_safe_file(LOCAL_DL_DIR, (name or "").strip())
    target.unlink()
    return {"ok": True, "files": _list_dir_files(LOCAL_DL_DIR, "/api/local-files/")}


# --------------------------- 网页更新推送与一键更新 ---------------------------

_UI_UPDATE_MAX_MANIFEST_BYTES = 256 * 1024
_UI_UPDATE_MAX_HTML_BYTES = 2 * 1024 * 1024
_UI_UPDATE_LOCK = asyncio.Lock()
_UI_MIRROR_HOSTS = ("raw.githubusercontent.com", "github.com", "gist.githubusercontent.com")
_UI_GITHUB_HOSTS = ("github.com", "api.github.com", "raw.githubusercontent.com", "gist.githubusercontent.com")
_UI_HTML_MARKERS = {
    "zweb": ("<html", "</html>", "Z-Library", 'id="q"', 'id="results"', 'id="pool"'),
    "landing": ("<html", "</html>", "ports.json", 'id="h"'),
}

_UI_UPDATE_DEFAULT = {
    "config": {
        "enabled": False,
        "sourceType": "github",
        "githubRepo": "",
        "githubBranch": "main",
        "manifestUrl": "",
        "zwebUrl": "",
        "landingUrl": "",
        "mirrorPrefix": "",
        "githubToken": "",
        "autoCheckMinutes": 30,
    },
    "cached": {
        "checkedAt": 0,
        "hasUpdate": False,
        "remoteVersion": "",
        "notes": "",
        "publishedAt": "",
        "changedTargets": [],
        "remoteFiles": {},
        "error": "",
        "lastAppliedAt": 0,
        "lastAppliedVersion": "",
    },
}


class UiUpdateConfigReq(BaseModel):
    enabled: Optional[bool] = None
    sourceType: Optional[str] = None
    githubRepo: Optional[str] = None
    githubBranch: Optional[str] = None
    manifestUrl: Optional[str] = None
    zwebUrl: Optional[str] = None
    landingUrl: Optional[str] = None
    mirrorPrefix: Optional[str] = None
    githubToken: Optional[str] = None
    autoCheckMinutes: Optional[int] = None


class UiUpdateTargetsReq(BaseModel):
    targets: Optional[list[str]] = None


def _load_ui_update() -> dict:
    out = json.loads(json.dumps(_UI_UPDATE_DEFAULT))
    p = Path(UI_UPDATE_FILE)
    if not p.exists():
        return out
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return out
    if not isinstance(data, dict):
        return out
    if isinstance(data.get("config"), dict):
        for k, v in data["config"].items():
            if k in out["config"]:
                out["config"][k] = v
    if isinstance(data.get("cached"), dict):
        for k, v in data["cached"].items():
            if k in out["cached"]:
                out["cached"][k] = v
    if out["config"].get("sourceType") not in ("github", "manifest", "direct"):
        out["config"]["sourceType"] = "github"
    try:
        out["config"]["autoCheckMinutes"] = max(5, int(out["config"].get("autoCheckMinutes") or 30))
    except (TypeError, ValueError):
        out["config"]["autoCheckMinutes"] = 30
    if not isinstance(out["cached"].get("changedTargets"), list):
        out["cached"]["changedTargets"] = []
    if not isinstance(out["cached"].get("remoteFiles"), dict):
        out["cached"]["remoteFiles"] = {}
    return out


def _atomic_write_bytes(dst: Path, raw: bytes, mode: int = 0o644) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(dir=str(dst.parent), prefix="." + dst.name + ".", suffix=".tmp", delete=False) as tf:
            tmp_path = tf.name
            tf.write(raw)
        try:
            os.chmod(tmp_path, mode)
        except OSError:
            pass
        os.replace(tmp_path, str(dst))
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise


def _save_ui_update(state: dict) -> None:
    p = Path(UI_UPDATE_FILE)
    raw = json.dumps(state, ensure_ascii=False, indent=2).encode("utf-8")
    _atomic_write_bytes(p, raw, mode=0o600)


def _ui_public_config(cfg: dict) -> dict:
    tok = str(cfg.get("githubToken") or "")
    out = dict(cfg)
    out["hasToken"] = bool(tok)
    out["githubToken"] = "***" if tok else ""
    return out


def _ui_target_path(target: str) -> Path:
    if target == "zweb":
        return Path(STATIC_DIR) / "index.html"
    if target == "landing":
        return Path(LANDING_DIR) / "index.html"
    raise HTTPException(400, f"未知更新目标: {target}")


def _ui_local_info() -> dict:
    info = {}
    for target in ("zweb", "landing"):
        p = _ui_target_path(target)
        bak = Path(str(p) + ".bak")
        exists = p.is_file()
        writable = bool(p.parent.exists() and os.access(p.parent, os.W_OK) and (not exists or os.access(p, os.W_OK)))
        size = 0
        mtime = 0
        sha256 = ""
        if exists:
            try:
                raw = p.read_bytes()
                st = p.stat()
                size = len(raw)
                mtime = int(st.st_mtime)
                sha256 = hashlib.sha256(raw).hexdigest()
            except OSError:
                exists = False
        info[target] = {
            "exists": exists,
            "writable": writable,
            "size": size,
            "mtime": mtime,
            "sha256": sha256,
            "shortSha": sha256[:8],
            "hasBackup": bak.is_file(),
        }
    return info


def _ui_status_payload(state: Optional[dict] = None) -> dict:
    st = state or _load_ui_update()
    return {
        "config": _ui_public_config(st["config"]),
        "local": _ui_local_info(),
        "cached": st["cached"],
    }


def _ui_is_github_host(host: str) -> bool:
    h = (host or "").strip().lower()
    return h in _UI_GITHUB_HOSTS or h.endswith(".github.com") or h.endswith(".githubusercontent.com")


def _ui_validate_url(url: str) -> urllib.parse.ParseResult:
    parsed = urllib.parse.urlparse((url or "").strip())
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        raise ValueError("仅支持 http:// 或 https:// 地址")
    if not UI_UPDATE_ALLOW_LOCAL:
        host = parsed.hostname
        try:
            infos = socket.getaddrinfo(host, None)
        except Exception as exc:
            raise ValueError(f"域名解析失败 ({host}): {str(exc)[:120]}") from exc
        if not infos:
            raise ValueError(f"域名解析无结果 ({host})")
        for item in infos:
            ip_str = str(item[4][0]).split("%")[0]
            ip_obj = ipaddress.ip_address(ip_str)
            if ip_obj in _FAKE_IP_NET:
                continue
            if (ip_obj.is_loopback or ip_obj.is_private or ip_obj.is_link_local
                    or ip_obj.is_multicast or ip_obj.is_unspecified or ip_obj.is_reserved):
                raise ValueError(f"SSRF 拦截：禁止访问内网或本机地址 ({host} -> {ip_str})")
    return parsed


class _UiSafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = _ui_validate_url(newurl)
        new_req = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new_req is not None and not _ui_is_github_host(parsed.hostname or ""):
            new_req.headers.pop("Authorization", None)
            new_req.unredirected_hdrs.pop("Authorization", None)
        return new_req


def _ui_fetch_bytes(url: str, max_bytes: int, token: str = "", mirror_prefix: str = "") -> bytes:
    raw_url = (url or "").strip()
    orig_parsed = urllib.parse.urlparse(raw_url)
    if orig_parsed.scheme.lower() not in ("http", "https") or not orig_parsed.hostname:
        raise ValueError("仅支持 http:// 或 https:// 地址")

    fetch_url = raw_url
    mp = (mirror_prefix or "").strip()
    if mp and (orig_parsed.hostname or "").lower() in _UI_MIRROR_HOSTS:
        prefix = mp.rstrip("/") + "/"
        if not raw_url.startswith(prefix):
            fetch_url = prefix + raw_url

    fetch_parsed = _ui_validate_url(fetch_url)
    handlers = [_UiSafeRedirectHandler()]
    pu = _active_proxy_url()
    if pu and pu.lower().startswith(("http://", "https://")):
        handlers.append(urllib.request.ProxyHandler({"http": pu, "https": pu}))
    elif UI_UPDATE_ALLOW_LOCAL:
        handlers.append(urllib.request.ProxyHandler({}))

    headers = {"User-Agent": "zweb-ui-updater/1.0", "Accept": "*/*"}
    if token and _ui_is_github_host(fetch_parsed.hostname or ""):
        headers["Authorization"] = "Bearer " + token.strip()

    opener = urllib.request.build_opener(*handlers)
    req = urllib.request.Request(fetch_url, headers=headers)
    with opener.open(req, timeout=20) as resp:
        data = resp.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f"远端文件体积超出限制（最大 {max_bytes} 字节）")
    return data


def _normalize_github_repo(raw: str) -> str:
    s = (raw or "").strip().rstrip("/")
    if not s:
        raise ValueError("请填写 GitHub 仓库（owner/repo）")
    if s.startswith(("http://", "https://")):
        s = urllib.parse.urlparse(s).path.strip("/")
    elif s.lower().startswith("github.com/"):
        s = s[len("github.com/"):].strip("/")
    parts = [p for p in s.split("/") if p]
    if len(parts) < 2:
        raise ValueError("GitHub 仓库格式应为 owner/repo")
    owner, repo = parts[0], parts[1]
    if repo.endswith(".git"):
        repo = repo[:-4]
    if not re.fullmatch(r"[A-Za-z0-9._-]+", owner) or not re.fullmatch(r"[A-Za-z0-9._-]+", repo):
        raise ValueError("GitHub 仓库格式应为 owner/repo")
    return f"{owner}/{repo}"


def _parse_manifest_payload(raw: bytes, base_url: str) -> tuple[str, str, str, dict]:
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Manifest JSON 必须是对象")
    version = str(data.get("version") or "").strip()
    notes = str(data.get("notes") or "").strip()
    published_at = str(data.get("publishedAt") or "").strip()
    files = data.get("files") or {}
    if not isinstance(files, dict):
        raise ValueError("Manifest files 字段格式无效")
    remote_files = {}
    for target in ("zweb", "landing"):
        entry = files.get(target)
        if isinstance(entry, str) and entry.strip():
            remote_files[target] = {
                "url": urllib.parse.urljoin(base_url, entry.strip()),
                "sha256": "",
            }
        elif isinstance(entry, dict) and str(entry.get("url") or "").strip():
            remote_files[target] = {
                "url": urllib.parse.urljoin(base_url, str(entry["url"]).strip()),
                "sha256": str(entry.get("sha256") or "").strip().lower(),
            }
    if not remote_files:
        raise ValueError("Manifest 中未包含 zweb 或 landing 目标文件")
    return version, notes, published_at, remote_files


def _ui_check_once_sync() -> dict:
    state = _load_ui_update()
    cfg = state["config"]
    cached = state["cached"]
    now = int(time.time())
    source_type = cfg.get("sourceType") or "github"
    tok = str(cfg.get("githubToken") or "").strip()
    mirror = str(cfg.get("mirrorPrefix") or "").strip()

    try:
        remote_version = ""
        notes = ""
        published_at = ""
        remote_files = {}

        if source_type == "manifest":
            m_url = str(cfg.get("manifestUrl") or "").strip()
            if not m_url:
                raise ValueError("请先配置 Manifest 清单地址")
            raw = _ui_fetch_bytes(m_url, _UI_UPDATE_MAX_MANIFEST_BYTES, token=tok, mirror_prefix=mirror)
            remote_version, notes, published_at, remote_files = _parse_manifest_payload(raw, m_url)

        elif source_type == "github":
            owner_repo = _normalize_github_repo(cfg.get("githubRepo") or "")
            branch = (cfg.get("githubBranch") or "main").strip() or "main"
            q_branch = urllib.parse.quote(branch, safe="/")
            m_url = f"https://raw.githubusercontent.com/{owner_repo}/{q_branch}/ui-manifest.json"
            try:
                raw = _ui_fetch_bytes(m_url, _UI_UPDATE_MAX_MANIFEST_BYTES, token=tok, mirror_prefix=mirror)
                remote_version, notes, published_at, remote_files = _parse_manifest_payload(raw, m_url)
            except urllib.error.HTTPError as exc:
                if exc.code != 404:
                    raise
                api_url = f"https://api.github.com/repos/{owner_repo}/commits/{q_branch}"
                c_raw = _ui_fetch_bytes(api_url, _UI_UPDATE_MAX_MANIFEST_BYTES, token=tok, mirror_prefix=mirror)
                c_data = json.loads(c_raw.decode("utf-8"))
                sha = str(c_data.get("sha") or "").strip()
                if not sha:
                    raise ValueError("GitHub commits API 未返回有效 sha")
                remote_version = sha[:8]
                c_obj = c_data.get("commit") or {}
                msg = str(c_obj.get("message") or "").strip()
                notes = msg.splitlines()[0].strip() if msg else ""
                published_at = str((c_obj.get("committer") or {}).get("date")
                                   or (c_obj.get("author") or {}).get("date") or "")
                remote_files = {
                    "zweb": {
                        "url": f"https://raw.githubusercontent.com/{owner_repo}/{q_branch}/zweb/static/index.html",
                        "sha256": "",
                    },
                    "landing": {
                        "url": f"https://raw.githubusercontent.com/{owner_repo}/{q_branch}/landing/index.html",
                        "sha256": "",
                    },
                }

        elif source_type == "direct":
            z_url = str(cfg.get("zwebUrl") or "").strip()
            l_url = str(cfg.get("landingUrl") or "").strip()
            if z_url:
                remote_files["zweb"] = {"url": z_url, "sha256": ""}
            if l_url:
                remote_files["landing"] = {"url": l_url, "sha256": ""}
            if not remote_files:
                raise ValueError("请至少填写一个直链 HTML 地址")
            notes = "直链 HTML 检测"

        else:
            raise ValueError(f"不支持的更新源类型: {source_type}")

        local = _ui_local_info()
        changed_targets = []
        direct_versions = []
        last_applied_version = str(cached.get("lastAppliedVersion") or "")

        for target, meta in remote_files.items():
            expected_sha = str(meta.get("sha256") or "").strip().lower()
            local_sha = str((local.get(target) or {}).get("sha256") or "").lower()
            if expected_sha:
                if expected_sha != local_sha:
                    changed_targets.append(target)
            elif source_type in ("manifest", "github"):
                if remote_version and remote_version != last_applied_version:
                    changed_targets.append(target)
            else:
                raw_html = _ui_fetch_bytes(meta["url"], _UI_UPDATE_MAX_HTML_BYTES, token=tok, mirror_prefix=mirror)
                r_sha = hashlib.sha256(raw_html).hexdigest().lower()
                direct_versions.append(r_sha[:8])
                if r_sha != local_sha:
                    changed_targets.append(target)

        if source_type == "direct" and not remote_version and direct_versions:
            remote_version = "+".join(direct_versions)

        cached.update({
            "checkedAt": now,
            "hasUpdate": len(changed_targets) > 0,
            "remoteVersion": remote_version,
            "notes": notes,
            "publishedAt": published_at,
            "changedTargets": changed_targets,
            "remoteFiles": remote_files,
            "error": "",
        })
    except Exception as exc:
        cached.update({
            "checkedAt": now,
            "hasUpdate": False,
            "changedTargets": [],
            "error": str(exc)[:300],
        })

    _save_ui_update(state)
    return state


async def _ui_check_once() -> dict:
    async with _UI_UPDATE_LOCK:
        return await asyncio.to_thread(_ui_check_once_sync)


def _ui_validate_html(target: str, raw: bytes) -> None:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HTTPException(400, f"{target} HTML 不是有效的 UTF-8 文本") from exc
    for marker in _UI_HTML_MARKERS[target]:
        if marker not in text:
            raise HTTPException(400, f"{target} HTML 安全校验失败：缺少关键标记 {marker}")


def _ui_apply_targets_sync(targets: Optional[list[str]] = None) -> tuple[list[str], str, dict]:
    state = _load_ui_update()
    cached = state["cached"]
    remote_files = cached.get("remoteFiles") or {}

    if not remote_files:
        state = _ui_check_once_sync()
        cached = state["cached"]
        remote_files = cached.get("remoteFiles") or {}
        if cached.get("error") or not remote_files:
            raise HTTPException(400, cached.get("error") or "没有可更新的远端目标")

    if targets:
        chosen = []
        for t in targets:
            if t not in ("zweb", "landing"):
                raise HTTPException(400, f"未知更新目标: {t}")
            if t not in remote_files:
                raise HTTPException(400, f"当前更新源未配置 {t} 目标")
            if t not in chosen:
                chosen.append(t)
    else:
        changed = [t for t in (cached.get("changedTargets") or []) if t in remote_files]
        chosen = changed or list(remote_files.keys())

    if not chosen:
        raise HTTPException(400, "没有可更新的目标")

    cfg = state["config"]
    tok = str(cfg.get("githubToken") or "").strip()
    mirror = str(cfg.get("mirrorPrefix") or "").strip()

    downloaded: dict[str, bytes] = {}
    for target in chosen:
        meta = remote_files[target]
        try:
            raw = _ui_fetch_bytes(meta["url"], _UI_UPDATE_MAX_HTML_BYTES, token=tok, mirror_prefix=mirror)
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(400, f"拉取 {target} 失败: {str(exc)[:200]}") from exc

        expected_sha = str(meta.get("sha256") or "").strip().lower()
        if expected_sha:
            actual_sha = hashlib.sha256(raw).hexdigest().lower()
            if actual_sha != expected_sha:
                raise HTTPException(400, f"{target} SHA-256 校验失败：期望 {expected_sha}，实际 {actual_sha}")

        _ui_validate_html(target, raw)
        downloaded[target] = raw

    for target, raw in downloaded.items():
        dst = _ui_target_path(target)
        try:
            if dst.exists():
                bak = Path(str(dst) + ".bak")
                _atomic_write_bytes(bak, dst.read_bytes(), mode=0o644)
            _atomic_write_bytes(dst, raw, mode=0o644)
        except OSError as exc:
            raise HTTPException(500, f"写入 {target} 失败: {str(exc)[:200]}") from exc

    applied = list(downloaded.keys())
    remaining = [t for t in (cached.get("changedTargets") or []) if t not in applied]
    applied_ver = str(cached.get("remoteVersion") or "")
    cached["lastAppliedAt"] = int(time.time())
    cached["lastAppliedVersion"] = applied_ver
    cached["changedTargets"] = remaining
    cached["hasUpdate"] = len(remaining) > 0
    cached["error"] = ""
    _save_ui_update(state)
    return applied, applied_ver, state


async def _ui_apply_targets(targets: Optional[list[str]] = None) -> tuple[list[str], str, dict]:
    async with _UI_UPDATE_LOCK:
        return await asyncio.to_thread(_ui_apply_targets_sync, targets)


def _ui_rollback_targets_sync(targets: Optional[list[str]] = None) -> tuple[list[str], dict]:
    state = _load_ui_update()
    if targets:
        chosen = []
        for t in targets:
            if t not in ("zweb", "landing"):
                raise HTTPException(400, f"未知回滚目标: {t}")
            if t not in chosen:
                chosen.append(t)
    else:
        chosen = [t for t in ("zweb", "landing") if Path(str(_ui_target_path(t)) + ".bak").is_file()]
        if not chosen:
            raise HTTPException(400, "没有找到可回滚的 .bak 备份")

    backups: dict[str, bytes] = {}
    for t in chosen:
        dst = _ui_target_path(t)
        bak = Path(str(dst) + ".bak")
        if not bak.is_file():
            raise HTTPException(400, f"{t} 没有可回滚的 .bak 备份")
        backups[t] = bak.read_bytes()

    for t, raw in backups.items():
        dst = _ui_target_path(t)
        try:
            _atomic_write_bytes(dst, raw, mode=0o644)
        except OSError as exc:
            raise HTTPException(500, f"回滚 {t} 失败: {str(exc)[:200]}") from exc

    state["cached"]["lastAppliedVersion"] = ""
    state["cached"]["error"] = ""
    _save_ui_update(state)
    return list(backups.keys()), state


@app.get("/api/ui-update/status", dependencies=[Depends(auth)])
async def ui_update_status():
    return _ui_status_payload()


@app.post("/api/ui-update/config", dependencies=[Depends(auth)])
async def ui_update_config(req: UiUpdateConfigReq):
    state = _load_ui_update()
    cfg = state["config"]
    if req.enabled is not None:
        cfg["enabled"] = bool(req.enabled)
    if req.sourceType is not None:
        st = req.sourceType.strip()
        if st not in ("github", "manifest", "direct"):
            raise HTTPException(400, "sourceType 必须是 github / manifest / direct")
        cfg["sourceType"] = st
    for field in ("githubRepo", "githubBranch", "manifestUrl", "zwebUrl", "landingUrl", "mirrorPrefix"):
        val = getattr(req, field)
        if val is not None:
            cfg[field] = str(val).strip()
    if not cfg.get("githubBranch"):
        cfg["githubBranch"] = "main"
    if req.githubToken is not None:
        tok = req.githubToken.strip()
        if tok and tok != "***":
            cfg["githubToken"] = tok
    if req.autoCheckMinutes is not None:
        try:
            cfg["autoCheckMinutes"] = max(5, int(req.autoCheckMinutes))
        except (TypeError, ValueError) as exc:
            raise HTTPException(400, "autoCheckMinutes 必须是整数") from exc
    state["cached"]["error"] = ""
    _save_ui_update(state)
    return {"ok": True, **_ui_status_payload(state)}


@app.post("/api/ui-update/check", dependencies=[Depends(auth)])
async def ui_update_check():
    state = await _ui_check_once()
    return {"ok": not bool(state["cached"].get("error")), **_ui_status_payload(state)}


@app.post("/api/ui-update/apply", dependencies=[Depends(auth)])
async def ui_update_apply(req: Optional[UiUpdateTargetsReq] = None):
    targets = req.targets if req else None
    applied, version, state = await _ui_apply_targets(targets)
    return {"ok": True, "applied": applied, "version": version, **_ui_status_payload(state)}


@app.post("/api/ui-update/rollback", dependencies=[Depends(auth)])
async def ui_update_rollback(req: Optional[UiUpdateTargetsReq] = None):
    targets = req.targets if req else None
    async with _UI_UPDATE_LOCK:
        restored, state = await asyncio.to_thread(_ui_rollback_targets_sync, targets)
    return {"ok": True, "restored": restored, **_ui_status_payload(state)}


async def _ui_update_auto_loop():
    while True:
        try:
            await asyncio.sleep(60)
            state = _load_ui_update()
            cfg = state["config"]
            if not cfg.get("enabled"):
                continue
            interval = max(5, int(cfg.get("autoCheckMinutes") or 30)) * 60
            last_chk = float(state["cached"].get("checkedAt") or 0)
            if time.time() - last_chk >= interval:
                await _ui_check_once()
        except asyncio.CancelledError:
            break
        except Exception as exc:
            try:
                st = _load_ui_update()
                st["cached"]["error"] = str(exc)[:300]
                _save_ui_update(st)
            except Exception:
                pass


@app.get("/")
async def index():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"),
                        headers={"Cache-Control": "no-store"})


@app.on_event("startup")
async def _startup():
    for d in (DL_DIR, LOCAL_DL_DIR, HOME / ".config" / "zlib", ACCOUNTS_DIR):
        try:
            d.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            print("[zweb] warn: cannot create " + str(d) + ": " + str(exc), flush=True)
    t = asyncio.create_task(_ui_update_auto_loop())
    _TASKS.add(t)
    t.add_done_callback(_TASKS.discard)
    print("[zweb] dl=" + str(DL_DIR) + " home=" + str(HOME)
          + " auth=" + ("on" if ZWEB_USER else "off")
          + " pool=" + str(len(load_pool())), flush=True)
