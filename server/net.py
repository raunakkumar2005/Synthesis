"""HTTP sessions: one for trusted APIs, one for untrusted user-supplied URLs."""
from __future__ import annotations

import ipaddress

import requests
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.util.retry import Retry

USER_AGENT = "SynthesisResearch/1.0"


class PatientRetry(Retry):
    """Waits as long as a server asks, unless that would stall a run.

    A daily quota can ask for many minutes; it is better to fail and let the
    caller move on to another provider.
    """

    MAX_WAIT_SECONDS = 45

    def get_retry_after(self, response):  # type: ignore[no-untyped-def]
        wait = super().get_retry_after(response)
        return wait if wait is None or wait <= self.MAX_WAIT_SECONDS else None


def build_api_session(retries: int = 3, statuses: tuple[int, ...] = (429, 500, 502, 503, 504), obey_waits: bool = True) -> requests.Session:
    """Session for known APIs; retries transient failures with 1s/2s/4s backoff.

    With `obey_waits`, a 429 reply that names a wait is retried even if it is not in `statuses`.
    """
    session = requests.Session()
    adapter = HTTPAdapter(max_retries=PatientRetry(
        total=retries, backoff_factor=1.0, status_forcelist=statuses, allowed_methods=["GET", "POST"],
        respect_retry_after_header=obey_waits,
    ), pool_maxsize=40)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers["User-Agent"] = USER_AGENT
    return session


class BlockedAddressError(requests.exceptions.InvalidURL):
    """A user-supplied URL led to a non-public network address."""


def is_public_address(value: str) -> bool:
    address = ipaddress.ip_address(value.split("%", 1)[0])
    if isinstance(address, ipaddress.IPv6Address):
        embedded = address.ipv4_mapped or address.sixtofour
        if embedded is not None:
            address = embedded
    return address.is_global and not address.is_multicast


class _PublicOnlyMixin:
    """Checks the address actually connected to, before any request is sent.

    Checking the socket rather than the URL also covers redirects and DNS
    rebinding, where a hostname resolves differently after being validated.
    """

    def _new_conn(self):  # type: ignore[no-untyped-def]
        sock = super()._new_conn()  # type: ignore[misc]
        peer = sock.getpeername()[0]
        if not is_public_address(peer):
            sock.close()
            raise BlockedAddressError("URL resolves to a non-public address")
        return sock


class _PublicHTTPConnection(_PublicOnlyMixin, HTTPConnection):
    pass


class _PublicHTTPSConnection(_PublicOnlyMixin, HTTPSConnection):
    pass


class _PublicHTTPPool(HTTPConnectionPool):
    ConnectionCls = _PublicHTTPConnection


class _PublicHTTPSPool(HTTPSConnectionPool):
    ConnectionCls = _PublicHTTPSConnection


class _PublicOnlyAdapter(HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = {"http": _PublicHTTPPool, "https": _PublicHTTPSPool}


def build_public_session() -> requests.Session:
    """Session for untrusted URLs; refuses loopback, private and link-local hosts."""
    session = requests.Session()
    session.trust_env = False  # a proxy would hide the real peer address
    session.max_redirects = 5
    session.mount("https://", _PublicOnlyAdapter())
    session.mount("http://", _PublicOnlyAdapter())
    session.headers["User-Agent"] = USER_AGENT
    return session


api_session = build_api_session()
# Model requests report rate limits to the caller, which may have another model free.
llm_session = build_api_session(statuses=(500, 502, 503, 504), obey_waits=False)
# Searches run side by side, so give up on a struggling database quickly.
search_session = build_api_session(retries=1, statuses=(500, 502, 503, 504))
# For optional extras, where trying once is enough.
quick_session = build_api_session(retries=0, statuses=())
public_session = build_public_session()
