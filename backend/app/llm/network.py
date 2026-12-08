"""Where a provider lives decides what may be sent to it (spec §9.6).

A provider counts as *local* only if its URL points at this machine or a private
network: localhost, a private/loopback IP, a single-label Docker service name such as
``ollama``, or a private DNS suffix (.local, .lan, .internal, .home.arpa). Anything
else is *cloud*, whatever the user labelled it — so "local only" can't be bypassed by
mislabelling a hosted API. No DNS lookups are made (they can change after the check).
"""

import ipaddress
from urllib.parse import urlsplit

_PRIVATE_SUFFIXES = (".local", ".lan", ".internal", ".home.arpa", ".localdomain")
# Our own containers and cloud metadata endpoints are never valid AI providers.
_FORBIDDEN_HOSTS = {"postgres", "redis", "backend", "worker", "nginx", "metadata.google.internal", "metadata"}
_FORBIDDEN_NETS = [ipaddress.ip_network(n) for n in ("169.254.0.0/16", "100.100.100.200/32", "fd00:ec2::254/128", "0.0.0.0/8")]


class UnsafeURL(ValueError):
    pass


def _ip(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return None


def validate_base_url(url: str) -> str:
    """Returns the normalised base URL or raises UnsafeURL with a user-facing message."""
    url = (url or "").strip().rstrip("/")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise UnsafeURL("Use an http:// or https:// address, e.g. http://ollama:11434/v1")
    if parts.username or parts.password:
        raise UnsafeURL("Don't put credentials in the URL; use the API key field.")
    if parts.query or parts.fragment:
        raise UnsafeURL("The base URL shouldn't contain ? or #.")
    host = parts.hostname.lower()
    if host in _FORBIDDEN_HOSTS:
        raise UnsafeURL("That address belongs to one of SpendSense's own services, not an AI provider.")
    ip = _ip(host)
    if ip is not None and any(ip in net for net in _FORBIDDEN_NETS):
        raise UnsafeURL("Cloud metadata and link-local addresses can't be used as AI providers.")
    return url


def is_local(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    if not host:
        return False
    if host == "localhost" or host.endswith(".localhost") or host == "host.docker.internal":
        return True
    ip = _ip(host)
    if ip is not None:
        return ip.is_private or ip.is_loopback
    if "." not in host:  # Docker/Kubernetes service names: ollama, vllm, lmstudio …
        return True
    return host.endswith(_PRIVATE_SUFFIXES)


def effective_type(declared: str, url: str) -> str:
    """Trust "cloud" as declared; trust "local" only when the URL really is local."""
    return "local" if declared == "local" and is_local(url) else "cloud"
