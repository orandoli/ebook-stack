"""Read groups and rotate a selected node via the Clash controller API."""

import json
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

if __package__ == "adapters":
    from core.errors import ZwebError
else:
    from ..core.errors import ZwebError


_GROUP_TYPES = ("Selector", "URLTest", "Fallback", "LoadBalance")


class ClashAPIError(ZwebError):
    """Controller transport or response failure."""


class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _group_path(group: str) -> str:
    # Dots are URL-safe but a name consisting of one or two dots is a path segment.
    segment = group.replace(".", "%2E") if group in (".", "..") else quote(group, safe="")
    return "/proxies/" + segment


class ClashClient:
    """Synchronous controller client. Async callers can use asyncio.to_thread."""

    def __init__(self, base_url: str, secret: str = "", *, timeout: float = 10, opener=None):
        base_url = base_url.strip().rstrip("/")
        try:
            url = urlsplit(base_url)
            host, _port = url.hostname, url.port
        except ValueError:
            raise ValueError("Invalid Clash controller URL") from None
        if (
            url.scheme not in ("http", "https") or not host
            or url.username is not None or url.password is not None
            or url.query or url.fragment or "?" in base_url or "#" in base_url
            or any(ord(char) <= 32 or ord(char) == 127 or char == "\\" for char in base_url)
        ):
            raise ValueError("Invalid Clash controller URL")
        if secret and any(ord(char) < 32 or ord(char) == 127 for char in secret):
            raise ValueError("Invalid Clash controller secret")
        self._base_url = base_url
        self._secret = secret
        self._timeout = timeout
        self._opener = opener if opener is not None else build_opener(ProxyHandler({}), _NoRedirects())

    def _request(self, path: str, *, target: str | None = None):
        body = None if target is None else json.dumps({"name": target}).encode("utf-8")
        request = Request(
            self._base_url + path,
            data=body,
            headers={"Content-Type": "application/json"},
            method="GET" if body is None else "PUT",
        )
        if self._secret:
            request.add_unredirected_header("Authorization", "Bearer " + self._secret)
        try:
            with self._opener.open(request, timeout=self._timeout) as response:
                status = getattr(response, "status", 200)
                if not 200 <= status < 300:
                    raise ClashAPIError("Clash controller returned an unsuccessful status")
                if body is None:
                    return json.load(response)
        except HTTPError as error:
            error.close()
            raise ClashAPIError("Clash controller returned an unsuccessful status") from None
        except (HTTPException, OSError, ValueError):
            raise ClashAPIError("Unable to read the Clash controller response") from None
        return None

    def list_groups(self) -> list[dict]:
        """Return the existing gateway's sorted summaries of supported groups."""
        data = self._request("/proxies")
        proxies = data.get("proxies") if isinstance(data, dict) else None
        if not isinstance(proxies, dict):
            raise ClashAPIError("Invalid Clash controller group list")
        groups = []
        for name, group in proxies.items():
            if isinstance(group, dict) and group.get("type") in _GROUP_TYPES:
                nodes = group.get("all")
                groups.append({
                    "name": name,
                    "type": group["type"],
                    "now": group.get("now"),
                    "count": len(nodes) if isinstance(nodes, list) else 0,
                })
        return sorted(groups, key=lambda group: group["name"])

    def get_group(self, group: str) -> dict | None:
        """Return a supported group or None when the entry is not a group."""
        if not group:
            return None
        data = self._request(_group_path(group))
        if isinstance(data, dict) and data.get("type") in _GROUP_TYPES:
            return data
        return None

    def switch_next(self, group: str) -> str:
        """Select the next node, wrapping to the first when necessary."""
        data = self.get_group(group)
        if data is None:
            return ""
        nodes = data.get("all")
        if not isinstance(nodes, list) or not nodes:
            return ""
        try:
            index = (nodes.index(data.get("now")) + 1) % len(nodes)
        except ValueError:
            index = 0
        target = nodes[index]
        if not isinstance(target, str) or not target:
            return ""
        self._request(_group_path(group), target=target)
        return target
