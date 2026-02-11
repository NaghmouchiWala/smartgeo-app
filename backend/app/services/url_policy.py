from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse


DEFAULT_ALLOWED_PARAMS = ("page", "p", "paged")
TRACKING_PARAM_PREFIXES = ("utm_", "pk_", "mc_")
TRACKING_PARAM_NAMES = {
    "_ga",
    "_gl",
    "dclid",
    "fbclid",
    "gclid",
    "igshid",
    "mc_cid",
    "mc_eid",
    "msclkid",
    "ref",
    "ref_src",
    "srsltid",
    "vero_id",
    "yclid",
}


def build_allowed_hosts(base_url: str) -> set[str]:
    parsed = urlparse(base_url)
    host = (parsed.hostname or "").lower()
    if not host:
        return set()

    hosts = {host}
    if host.startswith("www."):
        hosts.add(host.removeprefix("www."))
    else:
        hosts.add(f"www.{host}")
    return hosts


def is_host_in_scope(host: str, allowed_hosts: set[str], allow_subdomains: bool) -> bool:
    candidate = host.lower().strip(".")
    if candidate in allowed_hosts:
        return True
    if not allow_subdomains:
        return False
    for allowed in allowed_hosts:
        if candidate == allowed or candidate.endswith(f".{allowed}"):
            return True
    return False


def _is_tracking_param(key: str) -> bool:
    lowered = key.lower().strip()
    if lowered in TRACKING_PARAM_NAMES:
        return True
    return any(lowered.startswith(prefix) for prefix in TRACKING_PARAM_PREFIXES)


def strip_tracking_params(raw_url: str) -> str:
    parsed = urlparse(raw_url)
    if not parsed.query:
        return raw_url

    params = parse_qsl(parsed.query, keep_blank_values=True)
    filtered = [(k, v) for k, v in params if not _is_tracking_param(k)]
    canonical_query = urlencode(filtered, doseq=True)
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", canonical_query, ""))


def normalize_candidate_url(raw_url: str, parent_url: str | None = None) -> str:
    if parent_url:
        raw_url = urljoin(parent_url, raw_url)

    parsed = urlparse(raw_url.strip())
    scheme = (parsed.scheme or "https").lower()
    host = (parsed.hostname or "").lower().strip(".")

    if not host:
        return ""

    port = parsed.port
    netloc = host
    if port and not ((scheme == "https" and port == 443) or (scheme == "http" and port == 80)):
        netloc = f"{host}:{port}"

    path = parsed.path or "/"
    if path != "/" and path.endswith("/"):
        path = path[:-1]

    canonical_query = urlencode(
        [(k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True) if not _is_tracking_param(k)],
        doseq=True,
    )
    return urlunparse((scheme, netloc, path, "", canonical_query, ""))


def normalize_seed_url(raw_url: str) -> str:
    normalized = normalize_candidate_url(raw_url)
    if not normalized:
        return ""

    parsed = urlparse(normalized)
    path = parsed.path or "/"
    return urlunparse((parsed.scheme, parsed.netloc, path, "", "", ""))


def make_url_key(
    normalized_url: str,
    *,
    allow_params: list[str] | tuple[str, ...] | None = None,
    pagination_max: int = 10,
) -> str:
    parsed = urlparse(normalized_url)
    params = parse_qsl(parsed.query, keep_blank_values=True)
    allowed = {p.lower() for p in (allow_params or DEFAULT_ALLOWED_PARAMS)}

    filtered: list[tuple[str, str]] = []
    for key, value in params:
        lower_key = key.lower()
        if lower_key not in allowed:
            continue
        if lower_key in {"page", "p", "paged"}:
            try:
                page_value = int(value)
            except ValueError:
                continue
            if page_value < 1 or page_value > pagination_max:
                continue
            filtered.append((lower_key, str(page_value)))
            continue
        filtered.append((lower_key, value))

    filtered.sort(key=lambda pair: (pair[0], pair[1]))
    canonical_query = urlencode(filtered, doseq=True)
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", canonical_query, ""))


def compute_url_priority(
    *,
    url: str,
    depth: int,
    source: str,
    has_query: bool,
) -> int:
    score = 0
    if depth == 0:
        score += 100
    if source == "SITEMAP":
        score += 20
    lowered = url.lower()
    if "/product" in lowered or "/category" in lowered or "/categorie" in lowered:
        score += 10
    if has_query:
        score -= 50
    return score
