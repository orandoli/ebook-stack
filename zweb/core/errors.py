"""Shared classification for CLI failures."""

import re


class ZwebError(Exception):
    code = "zweb_error"
    retryable = False

    def __init__(self, message: str, *, returncode: int | None = None):
        super().__init__(message)
        self.returncode = returncode


class AuthExpiredError(ZwebError):
    code = "auth_expired"


class QuotaExhaustedError(ZwebError):
    code = "quota_exhausted"


class NetworkRetryableError(ZwebError):
    code = "network_retryable"
    retryable = True


class UpstreamCommandError(ZwebError):
    code = "upstream_command_error"


_QUOTA = re.compile(r"quota|daily limit|download limit|limit reached", re.I)
_AUTH = re.compile(
    r"not logged|authoriz|unauthor|forbidden|session expired|invalid token|login required|\b(?:401|403)\b",
    re.I,
)
_NETWORK = re.compile(
    r"timeout|timed out|deadline|connection refused|connection reset|reset by peer|"
    r"no such host|dns|tls|handshake|eof|unreachable|network is down|"
    r"diamwall|too many requests|\b(?:429|502|503|504)\b",
    re.I,
)


def classify_error(returncode: int, stdout: str = "", stderr: str = "") -> ZwebError:
    """Classify a failed command without placing raw output in the exception."""
    if returncode == 124:
        return NetworkRetryableError("upstream command timed out", returncode=returncode)

    # The CLI normally writes its failure to stderr. stdout can contain book titles.
    detail = stderr.strip() or stdout
    if _QUOTA.search(detail):
        return QuotaExhaustedError("upstream account quota exhausted", returncode=returncode)
    # An egress block can itself return 403. Prefer the network signature in that case.
    if returncode in (429, 502, 503, 504) or _NETWORK.search(detail):
        return NetworkRetryableError("upstream network request failed", returncode=returncode)
    if returncode in (401, 403) or _AUTH.search(detail):
        return AuthExpiredError("upstream authentication expired", returncode=returncode)
    return UpstreamCommandError("upstream command failed", returncode=returncode)
