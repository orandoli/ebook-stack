"""Run the zlib CLI with a caller-selected account and proxy."""

import asyncio
import json
import os
import re
import shlex
from collections.abc import Mapping, Sequence
from contextlib import suppress
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryFile
from typing import Any

if __package__ == "adapters":
    from core.errors import UpstreamCommandError, classify_error
else:
    from ..core.errors import UpstreamCommandError, classify_error


_ACCOUNT_ID = re.compile(r"[A-Za-z0-9_-]{1,40}")
_WINDOWS_DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", re.I)
_PROXY_ENV = (
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY",
    "http_proxy", "https_proxy", "all_proxy",
    "ZLIB_PROXY",
)
_COOKIE_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")
_COOKIE_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _split_bin(raw: str) -> list[str]:
    raw = raw.strip()
    if not raw:
        return ["zlib"]
    if os.name != "nt":
        return shlex.split(raw)

    # Use the same quote and backslash rules as Windows process arguments.
    import ctypes
    from ctypes import wintypes

    split = ctypes.windll.shell32.CommandLineToArgvW
    split.argtypes = (wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int))
    split.restype = ctypes.POINTER(wintypes.LPWSTR)
    free = ctypes.windll.kernel32.LocalFree
    free.argtypes = (wintypes.HLOCAL,)
    free.restype = wintypes.HLOCAL
    count = ctypes.c_int()
    args = split(raw, ctypes.byref(count))
    if not args:
        raise ValueError("Invalid zlib command")
    try:
        return args[:count.value]
    finally:
        free(args)


def parse_json(text: str | None) -> Any:
    """Read plain JSON or the first JSON object or array among log lines."""
    text = (text or "").strip().lstrip("\ufeff").lstrip()
    try:
        return json.loads(text)
    except RecursionError:
        return None
    except ValueError:
        decoder = json.JSONDecoder()
    for candidate in re.finditer(r"[\[{]", text):
        try:
            value, _ = decoder.raw_decode(text, candidate.start())
        except RecursionError:
            return None
        except ValueError:
            continue
        return value
    return None


def write_cookies(path: Path | str, host: str, userid: str | int, userkey: str) -> Path:
    """Write the Netscape-format credentials for one host via a private temporary file."""
    if not isinstance(host, str) or _COOKIE_CONTROL.search(host):
        raise ValueError("Invalid cookie host")
    host = host.removeprefix(".")
    if len(host) > 253 or not all(_COOKIE_LABEL.fullmatch(label) for label in host.split(".")):
        raise ValueError("Invalid cookie host")

    if isinstance(userid, int) and not isinstance(userid, bool):
        userid = str(userid)
    cookies = (("remix_userid", userid), ("remix_userkey", userkey))
    if any(not isinstance(value, str) or not value or _COOKIE_CONTROL.search(value)
           for _, value in cookies):
        raise ValueError("Invalid cookie credential")

    path = Path(path)
    temp_path = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=path.parent,
            prefix=".cookie-", delete=False,
        ) as stream:
            temp_path = Path(stream.name)
            stream.write("# Netscape HTTP Cookie File\n")
            for name, value in cookies:
                stream.write(f".{host}\tTRUE\t/\tTRUE\t0\t{name}\t{value}\n")
        temp_path.replace(path)
        temp_path = None
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
    return path


async def _reap_process(starting) -> None:
    try:
        process = await starting
    except OSError:
        return
    if process.returncode is None:
        with suppress(ProcessLookupError):
            process.kill()
    await process.wait()


class ZlibCliAdapter:
    """Run commands and cache a successful version result for this instance."""

    def __init__(self, settings, *, spawn=None):
        self._settings = settings
        self._spawn = spawn
        self._command = _split_bin(settings.zlib_bin)
        if not self._command[0]:
            raise ValueError("Invalid zlib command")
        self._version: str | None = None
        self._version_lock = asyncio.Lock()

    def _child_env(
        self,
        account: str | Mapping | None,
        domain: str | None,
        proxy_url: str,
    ) -> dict[str, str]:
        aid = account
        if isinstance(account, Mapping):
            aid = account.get("id", "")
            domain = domain or account.get("domain")
        env = dict(os.environ)
        home = Path(self._settings.home)
        if account is not None:
            if not isinstance(aid, str) or not _ACCOUNT_ID.fullmatch(aid):
                raise ValueError("Invalid zlib account ID")
            if os.name == "nt" and _WINDOWS_DEVICE.fullmatch(aid):
                raise ValueError("Invalid zlib account ID")
            home = Path(self._settings.accounts_dir).resolve() / aid
            home.mkdir(parents=True, exist_ok=True)
            actual = home.resolve()
            if home.is_symlink() or actual != home or actual.name != aid:
                raise ValueError("Invalid zlib account directory")
            env["XDG_CONFIG_HOME"] = str(home / ".config")
        else:
            home.mkdir(parents=True, exist_ok=True)

        env["HOME"] = str(home)
        if os.name == "nt":
            env["USERPROFILE"] = str(home)
            env["APPDATA"] = str(home / ".config")
        env["ZLIB_DOWNLOAD_DIR"] = str(self._settings.download_dir)
        domain = (domain or self._settings.default_domain).strip()
        if domain:
            env["ZLIB_DOMAIN"] = domain
        proxy_url = proxy_url or getattr(self._settings, "zlib_proxy", "")
        if proxy_url:
            env.update(dict.fromkeys(_PROXY_ENV, proxy_url))
        return env

    async def run(
        self,
        args: Sequence[str],
        *,
        timeout: float = 90,
        account: str | Mapping | None = None,
        domain: str | None = None,
        proxy_url: str = "",
    ) -> tuple[int, str, str]:
        """Return subprocess output on success and raise a classified error on failure."""
        try:
            env = self._child_env(account, domain, proxy_url)
        except OSError:
            raise UpstreamCommandError("Unable to prepare the zlib home directory") from None

        # File-backed output lets wait() finish even if a descendant still has
        # the CLI's stdout or stderr open.
        try:
            with TemporaryFile() as stdout, TemporaryFile() as stderr:
                returncode = await self._execute(args, env, stdout, stderr, timeout)
                stdout.seek(0)
                stderr.seek(0)
                # Read only the bytes present at exit if a descendant keeps writing.
                output = stdout.read(os.fstat(stdout.fileno()).st_size).decode("utf-8", errors="replace")
                error_output = stderr.read(os.fstat(stderr.fileno()).st_size).decode("utf-8", errors="replace")
        except TimeoutError:
            raise classify_error(124, stderr="timeout") from None
        except OSError:
            raise UpstreamCommandError("Unable to execute the zlib command") from None

        if returncode:
            raise classify_error(returncode, output, error_output)
        return 0, output, error_output

    async def _execute(self, args, env, stdout, stderr, timeout) -> int:
        spawn = self._spawn or asyncio.create_subprocess_exec
        starting = asyncio.ensure_future(spawn(
            *self._command, *args,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
            env=env,
        ))
        try:
            process = await asyncio.shield(starting)
            return await asyncio.wait_for(process.wait(), timeout)
        except (asyncio.CancelledError, TimeoutError, OSError):
            cleanup = asyncio.create_task(_reap_process(starting))
            cancellation = None
            while not cleanup.done():
                try:
                    await asyncio.shield(cleanup)
                except asyncio.CancelledError as error:
                    cancellation = error
            cleanup.result()
            if cancellation is not None:
                raise cancellation
            raise

    async def version(self) -> str:
        """Read the CLI version once. Call during startup to warm the cache."""
        async with self._version_lock:
            if self._version is None:
                _, stdout, stderr = await self.run(["version"], timeout=20)
                lines = (stdout.strip() or stderr.strip()).splitlines()
                self._version = lines[0] if lines else "unknown"
            return self._version
