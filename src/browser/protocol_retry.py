"""Transport settings for a fresh browser after an HTTP/2 navigation failure."""

import re


TRANSIENT_ERRORS = {
    "TimeoutError", "ERR_TIMED_OUT", "ERR_CONNECTION_TIMED_OUT",
    "ERR_CONNECTION_RESET", "ERR_CONNECTION_CLOSED", "ERR_NETWORK_CHANGED",
    "ERR_EMPTY_RESPONSE", "ERR_HTTP2_PROTOCOL_ERROR",
}


def navigation_error(exc):
    # Never copy URLs, query strings or Playwright call logs to a report.
    match = re.match(r"^(?:Page\.goto: )?net::(ERR_[A-Z0-9_]+)\b", str(exc))
    if match:
        code = match.group(1)
        if code in TRANSIENT_ERRORS or code in {
            "ERR_NAME_NOT_RESOLVED", "ERR_CONNECTION_REFUSED", "ERR_ABORTED",
            "ERR_CERT_AUTHORITY_INVALID", "ERR_CERT_DATE_INVALID",
            "ERR_CERT_COMMON_NAME_INVALID", "ERR_SSL_PROTOCOL_ERROR",
            "ERR_TOO_MANY_REDIRECTS", "ERR_BLOCKED_BY_CLIENT",
        }:
            return code
    return type(exc).__name__


def transport_options(http1):
    if http1:
        return {"args": ["--disable-http2", "--disable-quic"]}
    return {}
