from __future__ import annotations

import socket
from ipaddress import ip_address
from urllib.parse import urlparse

from app.services.env import is_prod_env


def _is_private_ip(ip: str) -> bool:
    try:
        addr = ip_address(ip)
    except ValueError:
        return True
    return bool(
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def assert_safe_public_http_url(url: str, *, allow_local_in_dev: bool = True) -> None:
    """
    Basic SSRF guard for production:
    - Only http/https
    - Host must resolve to public IPs (no localhost/private/link-local/etc.)

    In development, this check is relaxed to allow local testing unless
    `allow_local_in_dev` is explicitly disabled by the caller.
    """
    parsed = urlparse(url)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise ValueError("Only http/https URLs are allowed")

    host = parsed.hostname
    if not host:
        raise ValueError("Invalid URL: missing hostname")

    if not is_prod_env() and allow_local_in_dev:
        return

    if host.lower() == "localhost":
        raise ValueError("Unsafe hostname: localhost")

    port = parsed.port or (443 if scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        if is_prod_env():
            raise ValueError("DNS resolution failed")
        return

    ips = {info[4][0] for info in infos if info and info[4]}
    if not ips:
        raise ValueError("DNS resolution returned no IPs")

    for ip in ips:
        if _is_private_ip(ip):
            raise ValueError(f"Unsafe destination IP: {ip}")
