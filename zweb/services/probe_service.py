"""Domain reachability and EAPI classification service."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import re
import socket
import ssl
import urllib.error
import urllib.request
from typing import Any, Callable, Optional


UA_BROWSER = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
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

_FAKE_IP_NETS = (
    ipaddress.ip_network("198.18.0.0/15"),
    ipaddress.ip_network("2001:2::/48"),
)


def _is_fake_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return any(ip_obj.version == net.version and ip_obj in net for net in _FAKE_IP_NETS)


class _SafeProbeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, *, allow_fake_ip: bool = False):
        super().__init__()
        self._allow_fake_ip = allow_fake_ip

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        host = re.sub(r"^https?://", "", (newurl or "").strip()).split("/")[0].split(":")[0].strip("[]")
        if not host:
            raise urllib.error.URLError("empty redirect host")
        try:
            ips = [str(ipaddress.ip_address(host))]
        except ValueError:
            ips = _default_resolve(host)
        for ip_str in ips:
            ip_obj = ipaddress.ip_address(ip_str)
            if _is_fake_ip(ip_obj):
                if not self._allow_fake_ip:
                    raise urllib.error.URLError(f"redirect resolved to fake-IP: {ip_str}")
                continue
            if _is_forbidden_ip(ip_obj):
                raise urllib.error.URLError(f"redirect blocked to internal IP: {ip_str}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _default_resolve(host: str) -> list[str]:
    infos = socket.getaddrinfo(host, None)
    ips: list[str] = []
    for item in infos:
        ip_str = str(item[4][0]).split("%")[0]
        if ip_str not in ips:
            ips.append(ip_str)
    return ips


def _default_http_get(
    url: str, ua: str, timeout: float = 12.0, maxbytes: int = 16384, *, allow_fake_ip: bool = False,
) -> tuple[Optional[int], dict[str, Any], bytes, str]:
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    opener = urllib.request.build_opener(
        _SafeProbeRedirectHandler(allow_fake_ip=allow_fake_ip),
        urllib.request.HTTPSHandler(context=ctx),
    )
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "*/*"})
    try:
        with opener.open(req, timeout=timeout) as resp:
            return resp.status, dict(resp.headers), resp.read(maxbytes), ""
    except urllib.error.HTTPError as exc:
        body = b""
        try:
            body = exc.read(maxbytes)
        except Exception:
            pass
        return exc.code, dict(exc.headers), body, ""
    except Exception as exc:
        return None, {}, b"", str(exc)[:200]


def classify(status: Optional[int], headers: dict[str, Any], body: bytes, error: str = "") -> str:
    """Classify a single HTTP probe response."""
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


def _is_forbidden_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return bool(
        ip_obj.is_loopback
        or ip_obj.is_private
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_unspecified
        or ip_obj.is_reserved
    )


class ProbeService:
    """Probe Z-Library domains and classify EAPI vs block/challenge pages."""

    def __init__(
        self,
        *,
        resolver: Optional[Callable[[str], list[str]]] = None,
        fetch: Optional[Callable[[str, str], tuple[Optional[int], dict[str, Any], bytes, str]]] = None,
    ):
        self._resolver = resolver or _default_resolve
        self._fetch = fetch or _default_http_get

    def probe_domain_sync(self, domain: str, *, allow_fake_ip: bool = False) -> dict[str, Any]:
        d = (domain or "").strip().rstrip("/")
        if not d:
            return {
                "domain": "",
                "verdict": "unknown",
                "ok": False,
                "label": "未知",
                "advice": "",
                "detail": "域名是空的",
                "checks": [],
            }
        if not d.startswith(("http://", "https://")):
            d = "https://" + d
        host = re.sub(r"^https?://", "", d).split("/")[0].split(":")[0].strip("[]")

        out: dict[str, Any] = {"domain": d, "host": host, "ok": False, "checks": []}

        # Reject IP literals in internal/reserved ranges before DNS lookup
        try:
            literal_ip = ipaddress.ip_address(host)
        except ValueError:
            literal_ip = None

        if literal_ip is not None:
            ips = [str(literal_ip)]
        else:
            try:
                ips = self._resolver(host)
                if not ips:
                    raise OSError("no DNS records")
            except Exception as exc:
                out["checks"].append({"step": "dns", "ok": False, "detail": str(exc)[:120]})
                out.update({
                    "verdict": "blocked",
                    "label": "连不上",
                    "advice": VERDICTS["blocked"][1],
                    "detail": "DNS 解析失败：" + str(exc)[:120],
                })
                return out

        for ip_str in ips:
            ip_obj = ipaddress.ip_address(ip_str)
            if _is_fake_ip(ip_obj):
                out["fakeIp"] = True
                if not allow_fake_ip:
                    out["checks"].append({"step": "dns", "ok": True, "detail": ip_str})
                    msg = "fake-IP（" + ip_str + "）：本机 DNS 被代理软件接管，结果代表代理出口，不是直连"
                    out["checks"].append({"step": "dns", "ok": False, "detail": msg})
                    out.update({
                        "verdict": "blocked",
                        "label": "连不上",
                        "advice": "本机 DNS 返回代理 fake-IP，无法确认直连可达性",
                        "detail": msg,
                        "ok": False,
                    })
                    return out
                continue
            if _is_forbidden_ip(ip_obj):
                msg = "拒绝探测内网/本机地址：" + ip_str
                out["checks"].append({"step": "dns", "ok": False, "detail": msg})
                out.update({
                    "verdict": "blocked",
                    "label": "连不上",
                    "advice": "只允许探测公网域名",
                    "detail": msg,
                    "ok": False,
                })
                return out

        out["checks"].append({"step": "dns", "ok": True, "detail": ips[0]})

        def _do_fetch(u: str, ua: str):
            if self._fetch is _default_http_get:
                return _default_http_get(u, ua, allow_fake_ip=allow_fake_ip)
            return self._fetch(u, ua)

        st, hd, body, err = _do_fetch(d + "/", UA_BROWSER)
        home_v = classify(st, hd, body, err)
        out["checks"].append({
            "step": "home",
            "ok": st is not None,
            "status": st,
            "verdict": home_v,
            "server": str(hd.get("Server", "")),
            "error": err,
        })

        st2, hd2, body2, err2 = _do_fetch(d + "/eapi/info/domains", UA_CLI)
        api_v = classify(st2, hd2, body2, err2)
        out["checks"].append({
            "step": "eapi",
            "ok": api_v == "eapi",
            "status": st2,
            "verdict": api_v,
            "server": str(hd2.get("Server", "")),
            "error": err2,
        })

        verdict = api_v if api_v != "unknown" else home_v
        label, advice = VERDICTS.get(verdict, VERDICTS["unknown"])
        out.update({
            "verdict": verdict,
            "label": label,
            "advice": advice,
            "ok": verdict == "eapi",
        })

        detail = {
            "cloudflare": "Cloudflare 人机验证挡住命令行。解法：浏览器过盾后导出 cookie（含 cf_clearance）导入网关。",
            "diamwall": "DiamWall 只放行浏览器。换域名，或给 CLI 配 ZLIB_PROXY 换出口。",
            "navsite": "这是导航/展示页，不是 Z-Library 本体，没有 /eapi 接口。从它页面里挑真域名来试。",
            "blocked": "连不上（TLS 重置/超时），换域名或配代理。",
            "eapi": "EAPI 正常，可以直接登录。",
            "notfound": "域名活着但这个路径没接口，试试根路径或换域名。",
        }.get(verdict, (out["checks"][-1].get("error") or "")[:200])
        out["detail"] = detail
        return out

    async def probe_domain(self, domain: str, *, allow_fake_ip: bool = False) -> dict[str, Any]:
        return await asyncio.to_thread(self.probe_domain_sync, domain, allow_fake_ip=allow_fake_ip)

    async def probe_pool(self, accounts: list[dict[str, Any]]) -> dict[str, Any]:
        if not accounts:
            return {"results": []}
        tasks = [self.probe_domain(str(a.get("domain") or "")) for a in accounts]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        out = []
        for acct, res in zip(accounts, results):
            if isinstance(res, Exception):
                out.append({
                    "id": acct["id"],
                    "verdict": "unknown",
                    "ok": False,
                    "detail": str(res)[:200],
                })
            else:
                res["id"] = acct["id"]
                res["accountDomain"] = acct.get("domain", "")
                out.append(res)
        return {"results": out}
