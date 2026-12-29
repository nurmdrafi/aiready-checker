"""Deterministic website checks with evidence and actionable recommendations."""
import json
import re
import socket
import ipaddress
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import httpx
import httpcore
from protego import Protego

from .models import AuditReport, CheckResult

# Keep intent categories separate: robots policy is a site-owner choice, not a
# single blanket "more bots is better" setting.
AGENTS = {
    "training": ["GPTBot", "ClaudeBot", "Google-Extended", "CCBot", "Bytespider", "Applebot-Extended", "Meta-ExternalAgent", "Amazonbot"],
    "search": ["OAI-SearchBot", "PerplexityBot", "Claude-SearchBot", "DuckAssistBot"],
    "user_fetch": ["ChatGPT-User", "Perplexity-User", "Claude-User"],
}


class _PublicNetworkBackend(httpcore.SyncBackend):
    """Resolve once per TCP connection, validate every result, then dial that IP."""
    def connect_tcp(self, host: str, port: int, timeout=None, local_address=None, socket_options=None):
        try:
            addresses = [ipaddress.ip_address(host)]
        except ValueError:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            addresses = list(dict.fromkeys(ipaddress.ip_address(info[4][0]) for info in infos))
        if not addresses or any(not addr.is_global for addr in addresses):
            raise ValueError(f"Refusing non-public destination: {host}")
        # The TLS layer still receives the original URL hostname for SNI and
        # certificate validation; only the underlying TCP dial uses each IP.
        last_error = None
        for address in addresses:
            try:
                return super().connect_tcp(str(address), port, timeout, local_address, socket_options)
            except (httpcore.NetworkError, OSError) as exc:
                last_error = exc
        if last_error:
            raise last_error
        raise OSError(f"No connectable public addresses for {host}")


class PublicHTTPTransport(httpx.HTTPTransport):
    """HTTPX transport that pins each connection to a vetted DNS answer."""
    def __init__(self, timeout: float):
        super().__init__(trust_env=False, retries=0)
        previous = self._pool
        self._pool = httpcore.ConnectionPool(
            ssl_context=previous._ssl_context,
            max_connections=previous._max_connections,
            max_keepalive_connections=previous._max_keepalive_connections,
            keepalive_expiry=previous._keepalive_expiry,
            http1=previous._http1,
            http2=previous._http2,
            retries=0,
            network_backend=_PublicNetworkBackend(),
        )
        previous.close()


class PageParser(HTMLParser):
    """Extract small, auditable facts from initial HTML without executing JS."""
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.description = ""
        self.headings = {"h1": 0, "h2": 0, "h3": 0}
        self.image_count = 0
        self.images_with_alt = 0
        self.language = ""
        self.jsonld_blocks: List[str] = []
        self.schema_types: List[str] = []
        self.schema_org_context = False
        self.links: List[dict] = []
        self.in_title = False
        self.in_jsonld = False
        self.ignored_content: Optional[str] = None
        self.jsonld_text = ""
        self.in_heading: Optional[str] = None
        self.initial_text = 0

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if self.ignored_content:
            return
        a = dict(attrs)
        if tag in ("script", "style", "noscript"):
            if tag == "script" and a.get("type", "").lower() == "application/ld+json":
                self.in_jsonld = True
                self.jsonld_text = ""
            else:
                self.ignored_content = tag
            return
        if tag == "html": self.language = a.get("lang", "")
        if tag == "title": self.in_title = True
        if tag == "meta" and a.get("name", "").lower() == "description": self.description = a.get("content", "")
        if tag == "meta" and a.get("property", "").lower().startswith("og:"): self.links.append({"og": a.get("property", "")})
        if tag == "link": self.links.append({"rel": a.get("rel", "").lower(), "type": a.get("type", "").lower(), "href": a.get("href", "")})
        if tag in self.headings:
            self.headings[tag] += 1
            self.in_heading = tag
        if tag == "img":
            self.image_count += 1
            if a.get("alt") is not None: self.images_with_alt += 1

    def handle_endtag(self, tag: str) -> None:
        if self.ignored_content:
            if tag == self.ignored_content:
                self.ignored_content = None
            return
        if tag == "title": self.in_title = False
        if tag in self.headings and self.in_heading == tag: self.in_heading = None
        if tag == "script" and self.in_jsonld:
            self.in_jsonld = False
            self.jsonld_blocks.append(self.jsonld_text)
            try:
                data = json.loads(self.jsonld_text)
            except (ValueError, TypeError):
                return

            def has_schema_context(value: Any) -> bool:
                if isinstance(value, str): return "schema.org" in value.lower()
                if isinstance(value, list): return any(has_schema_context(item) for item in value)
                if isinstance(value, dict):
                    return any(key == "@vocab" and isinstance(item, str) and "schema.org" in item.lower()
                               for key, item in value.items())
                return False

            def collect(value: Any) -> None:
                if isinstance(value, dict):
                    self.schema_org_context = self.schema_org_context or has_schema_context(value.get("@context"))
                    typ = value.get("@type")
                    if isinstance(typ, str): self.schema_types.append(typ)
                    elif isinstance(typ, list): self.schema_types.extend(str(x) for x in typ if x)
                    graph = value.get("@graph")
                    if graph is not None: collect(graph)
                elif isinstance(value, list):
                    for item in value: collect(item)
            collect(data)

    def handle_data(self, data: str) -> None:
        if self.ignored_content:
            return
        if self.in_title: self.title += data
        if self.in_jsonld: self.jsonld_text += data
        elif self.in_heading is None: self.initial_text += len(data.strip())


def _llms_facts(text: str) -> dict:
    lines = text.splitlines()
    links = []
    for line in lines:
        match = re.match(r"\s*[-*]\s+\[([^]]+)\]\(([^)]+)\)(?::\s*(.*))?", line)
        if match:
            links.append({"title": match.group(1), "url": match.group(2), "description": match.group(3) or ""})
    return {"h1": any(line.startswith("# ") for line in lines), "summary_blockquote": any(line.startswith(">") for line in lines), "links": links, "structured_links": len(links), "approx_tokens": len(text.split()), "characters": len(text)}


def _result(name: str, score: int, maximum: int, summary: str, details: dict, recommendation: str = "") -> CheckResult:
    status = "pass" if score == maximum else ("partial" if score else "fail")
    return CheckResult(name, score, maximum, status, summary, details, [recommendation] if recommendation else [])


def _is_html_response(response: httpx.Response) -> bool:
    content_type = response.headers.get("content-type", "").lower()
    if "text/html" in content_type or "application/xhtml+xml" in content_type:
        return True
    prefix = response.text[:1024].lstrip().lower()
    return bool(re.match(r"(?:<!doctype\s+html|<html(?:\s|>))", prefix))


def _public_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Only credential-free absolute HTTP(S) URLs are allowed")
    host = parsed.hostname
    try:
        addresses = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            addresses = [ipaddress.ip_address(item[4][0]) for item in socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)]
        except OSError as exc:
            raise ValueError(f"Could not resolve destination host {host}: {exc}") from exc
    if not addresses or any(not a.is_global for a in addresses):
        raise ValueError(f"Refusing non-public destination: {host}")


def _fetch(client: httpx.Client, url: str, *, headers: Optional[dict] = None,
           allow_cross_origin_redirects: bool = False, max_bytes: Optional[int] = 5_000_000) -> Tuple[Optional[httpx.Response], Optional[str]]:
    try:
        current = url
        for _ in range(6):
            _public_url(current)
            with client.stream("GET", current, headers=headers, follow_redirects=False) as streamed:
                if streamed.is_redirect:
                    location = streamed.headers.get("location")
                    if not location: return httpx.Response(streamed.status_code, headers=streamed.headers, request=streamed.request), None
                    destination = urljoin(str(streamed.url), location)
                    if (not allow_cross_origin_redirects and
                            urlparse(destination).netloc.lower() != urlparse(current).netloc.lower()):
                        return httpx.Response(streamed.status_code, headers=streamed.headers, request=streamed.request), None
                    current = destination
                    continue
                body = bytearray()
                for chunk in streamed.iter_bytes():
                    body.extend(chunk)
                    if max_bytes is not None and len(body) > max_bytes:
                        return None, f"response exceeds {max_bytes}-byte limit"
                response = httpx.Response(streamed.status_code, headers=streamed.headers, content=bytes(body), request=streamed.request)
                return response, None
        return None, "redirect limit exceeded"
    except (httpx.HTTPError, ValueError, OSError) as exc:
        return None, f"{type(exc).__name__}: {exc}"


def _sitemap(data: str) -> dict:
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", data, re.I):
        return {"valid": False, "error": "DTD/entity declarations are not allowed", "urls": [], "sitemaps": []}
    if len(data.encode("utf-8", errors="replace")) > 2_000_000:
        return {"valid": False, "error": "sitemap exceeds 2 MB limit", "urls": [], "sitemaps": []}
    try:
        root = ET.fromstring(data)
        kind = root.tag.rsplit("}", 1)[-1]
        if kind not in ("urlset", "sitemapindex"):
            raise ValueError("root must be urlset or sitemapindex")
        key = "sitemap" if kind == "sitemapindex" else "url"
        locs = []
        for node in root.findall(f".//{{*}}{key}/{{*}}loc"):
            if node.text:
                target = node.text.strip()
                parsed = urlparse(target)
                if parsed.scheme not in ("http", "https") or not parsed.hostname:
                    raise ValueError("loc must contain an absolute HTTP(S) URL")
                locs.append(target)
                if len(locs) > 10_000: raise ValueError("sitemap entry limit exceeded")
        return {"valid": True, "type": kind, "urls": locs if kind == "urlset" else [], "sitemaps": locs if kind == "sitemapindex" else []}
    except (ET.ParseError, ValueError) as exc:
        return {"valid": False, "error": str(exc), "urls": [], "sitemaps": []}



def _live_agent_probes(client: httpx.Client, url: str) -> List[dict]:
    results = []
    for category, agents in AGENTS.items():
        for agent in agents:
            response, error = _fetch(client, url, headers={"User-Agent": agent}, max_bytes=64_000)
            status = response.status_code if response else None
            classification = ("network_error" if error else
                              "blocked_or_rate_limited" if status in (403, 429) else
                              "server_error" if status is not None and status >= 500 else
                              "responded" if status is not None and 200 <= status < 400 else "http_error")
            results.append({"agent": agent, "intent": category, "status": status,
                            "classification": classification, "error": error,
                            "server": response.headers.get("server") if response else None})
    return results


def _sitemap_page_probes(client: httpx.Client, urls: List[str], origin: str, limit: int) -> List[dict]:
    results = []
    seen = set()
    for target in urls:
        parsed = urlparse(target)
        if parsed.netloc.lower() != origin.lower() or target in seen:
            continue
        seen.add(target)
        response, error = _fetch(client, target, max_bytes=128_000)
        results.append({"url": target, "status": response.status_code if response else None,
                        "content_type": response.headers.get("content-type") if response else None,
                        "error": error})
        if len(results) >= limit:
            break
    return results


def audit(url: str, timeout: float = 15.0, *, probe_user_agents: bool = False, sitemap_pages: int = 0) -> AuditReport:
    """Audit a public HTTP(S) URL. Raises ValueError for invalid input and
    RuntimeError if the main page cannot be fetched successfully.
    """
    if not 0 <= sitemap_pages <= 50:
        raise ValueError("sitemap_pages must be between 0 and 50")
    parsed = urlparse(url)
    _public_url(url)
    base = f"{parsed.scheme}://{parsed.netloc}"
    headers = {"User-Agent": "aiready-checker/0.1 (+https://github.com/nurmdrafi/aiready-checker)", "Accept-Encoding": "identity"}
    with httpx.Client(timeout=timeout, follow_redirects=False, headers=headers, transport=PublicHTTPTransport(timeout)) as client:
        page, error = _fetch(client, url, allow_cross_origin_redirects=True)
        if page is None:
            raise RuntimeError(f"Could not fetch {url}: {error}")
        if page.status_code >= 400 or page.is_redirect:
            raise RuntimeError(f"Main page did not reach a successful response (HTTP {page.status_code}): {page.url}")
        # Audit the final public origin after safe redirects, not the empty
        # redirect response or the pre-redirect hostname.
        parsed = urlparse(str(page.url))
        base = f"{parsed.scheme}://{parsed.netloc}"
        url = str(page.url)
        parser = PageParser()
        parser.feed(page.text)
        checks: List[CheckResult] = []

        robots_url = base + "/robots.txt"
        robots_res, robots_error = _fetch(client, robots_url, max_bytes=1_000_000)
        robots_html = bool(robots_res and robots_res.status_code == 200 and _is_html_response(robots_res))
        robots_text = robots_res.text if robots_res and robots_res.status_code == 200 and not robots_html else ""
        robots_state = ("network_error" if robots_error else
                        "missing_4xx" if robots_res and 400 <= robots_res.status_code < 500 else
                        "unreachable_5xx" if robots_res and robots_res.status_code >= 500 else
                        "invalid_html" if robots_html else
                        "empty" if robots_res and not robots_res.text.strip() else "available")
        decisions: Dict[str, Dict[str, bool]] = {}
        delays: Dict[str, Optional[float]] = {}
        if robots_text:
            policy = Protego.parse(robots_text)
            for category, agents in AGENTS.items():
                decisions[category] = {agent: bool(policy.can_fetch(url, agent)) for agent in agents}
            for agents in AGENTS.values():
                for agent in agents:
                    delay = policy.crawl_delay(agent)
                    if delay is not None: delays[agent] = delay
            visibility_agents = [agent for category in ("search", "user_fetch") for agent in AGENTS[category]]
            allowed_visibility = sum(decisions[c][agent] for c in ("search", "user_fetch") for agent in AGENTS[c])
            visibility_total = len(visibility_agents)
            robots_score = round(20 * allowed_visibility / visibility_total)
            summary = f"{allowed_visibility}/{visibility_total} search/user-fetch agents are permitted; training agents reported separately"
        else:
            robots_score = 10 if robots_state in ("missing_4xx", "empty") else 0
            summary = {
                "missing_4xx": f"robots.txt unavailable (HTTP {robots_res.status_code}); access is unspecified",
                "empty": "robots.txt is empty; access is unspecified",
                "unreachable_5xx": f"robots.txt unreachable (HTTP {robots_res.status_code}); RFC 9309 calls for complete disallow while unreachable",
                "network_error": "robots.txt network error; RFC 9309 calls for complete disallow while unreachable",
                "invalid_html": "robots.txt endpoint returned HTML, not a robots policy",
            }.get(robots_state, "robots.txt is unavailable; crawler policy could not be determined")
        checks.append(_result("robots.txt AI crawler policy", robots_score, 20, summary,
            {"present": bool(robots_text), "state": robots_state, "status": robots_res.status_code if robots_res else None, "fetch_error": robots_error, "html_response_rejected": robots_html,
             "agents_by_intent": decisions or {"status": "unspecified (default allow convention)"},
             "crawl_delay_seconds": delays,
             "note": "Training-agent policy is informational; opting out of training does not itself reduce search visibility."},
            "Review each intent group separately: training, search discovery, and user-triggered fetches."))

        robots_sitemaps = re.findall(r"^\s*sitemap\s*:\s*(\S+)", robots_text, re.I | re.M)[:5]
        sitemap_targets = [base + "/sitemap.xml"] + robots_sitemaps
        sitemap_evidence = []
        sitemap_urls: List[str] = []
        for target in sitemap_targets:
            try:
                _public_url(target)
                sitemap_response, fetch_error = _fetch(client, target, max_bytes=2_000_000)
                parsed_map = _sitemap(sitemap_response.text) if sitemap_response and sitemap_response.status_code == 200 else {"valid": False}
                sitemap_urls.extend(parsed_map.get("urls", []))
                sitemap_evidence.append({"url": target, "status": sitemap_response.status_code if sitemap_response else None, "valid": parsed_map["valid"], "type": parsed_map.get("type"), "entry_count": len(parsed_map.get("urls", [])), "fetch_error": fetch_error})
            except ValueError as exc:
                sitemap_evidence.append({"url": target, "valid": False, "fetch_error": str(exc)})
        sitemap_found = any(item["valid"] for item in sitemap_evidence)
        checks.append(_result("XML sitemap", 10 if sitemap_found else 0, 10,
            "Valid XML sitemap found" if sitemap_found else "No valid XML sitemap found",
            {"found_at_standard_path": bool(sitemap_evidence and sitemap_evidence[0]["valid"]), "declared_in_robots": robots_sitemaps, "sitemaps": sitemap_evidence},
            "Publish a sitemap (or declare its URL in robots.txt) so crawlers can discover pages."))
        if sitemap_pages:
            sampled_pages = _sitemap_page_probes(client, sitemap_urls, parsed.netloc, sitemap_pages)
            checks.append(CheckResult(
                "Sitemap page response sample (live, non-scoring)", 0, 0, "info",
                f"Checked {len(sampled_pages)} same-origin sitemap URLs; this is a bounded sample, not a full-site guarantee",
                {"requested_limit": sitemap_pages, "checked": len(sampled_pages), "pages": sampled_pages,
                 "note": "Only same-origin URLs are requested; each response is capped at 128 KB."},
                ["Review non-2xx responses; this sample cannot verify all sitemap URLs."]))

        llms: Dict[str, str] = {}
        llms_fetch: Dict[str, Optional[str]] = {}
        for path in ("/llms.txt", "/llms-full.txt"):
            response, fetch_error = _fetch(client, base + path, max_bytes=1_000_000)
            html_response = bool(response and response.status_code == 200 and _is_html_response(response))
            llms[path] = response.text if response and response.status_code == 200 and not html_response else ""
            llms_fetch[path] = "HTML response rejected" if html_response else fetch_error
        text = llms["/llms.txt"]
        if text:
            facts = _llms_facts(text)
            # Validate a bounded number of same-origin links only; don't fetch arbitrary hosts from a document.
            checked, link_results = 0, []
            for item in facts["links"][:20]:
                target = urljoin(base + "/", item["url"])
                if urlparse(target).netloc != parsed.netloc: continue
                checked += 1
                # Don't follow a same-origin link's redirect to an unrelated host.
                link_res, link_error = _fetch(client, target)
                link_results.append({"url": target, "status": link_res.status_code if link_res else None,
                                     "ok": bool(link_res and 200 <= link_res.status_code < 300),
                                     "redirect_location": link_res.headers.get("location") if link_res and 300 <= link_res.status_code < 400 else None,
                                     "error": link_error})
            facts["same_origin_links_checked"] = checked
            facts["same_origin_links"] = link_results
            same_origin_links = [item for item in facts["links"] if urlparse(urljoin(base + "/", item["url"])).netloc == parsed.netloc]
            valid_links = sum(bool(item["ok"]) for item in link_results)
            link_quality = (valid_links / len(same_origin_links)) if same_origin_links else None
            facts["same_origin_link_success_rate"] = link_quality
            points = (7 + (4 if facts["h1"] else 0) + (3 if facts["summary_blockquote"] else 0)
                      + (2 if facts["structured_links"] else 0) + (4 if link_quality == 1 else (2 if link_quality is not None and link_quality > 0 else 0)))
            facts["llms_full_present"] = bool(llms["/llms-full.txt"])
            facts["llms_full_structure"] = _llms_facts(llms["/llms-full.txt"]) if llms["/llms-full.txt"] else None
            facts["fetch_errors"] = llms_fetch
            checks.append(_result("llms.txt knowledge file", points, 20, "llms.txt found; format, link targets, and llms-full.txt checked", facts,
                "Use an H1, summary blockquote, descriptive Markdown links, and verify same-origin targets."))
        else:
            checks.append(_result("llms.txt knowledge file", 0, 20, "No /llms.txt found", {"present": False,
                "llms_full_present": bool(llms["/llms-full.txt"]), "fetch_errors": llms_fetch},
                "Add /llms.txt with a concise site summary and links to important pages."))

        rel_alternate = any(x.get("type") == "text/markdown" and "alternate" in x.get("rel", "").split() for x in parser.links)
        rel_describedby = any("describedby" in x.get("rel", "").split() and "llms.txt" in x.get("href", "").lower() for x in parser.links)
        md_res, md_error = _fetch(client, url, headers={"Accept": "text/markdown"})
        md_html = bool(md_res and _is_html_response(md_res))
        negotiation = bool(md_res and 200 <= md_res.status_code < 300 and not md_html and "markdown" in md_res.headers.get("content-type", "").lower())
        varies_accept = bool(md_res and "accept" in md_res.headers.get("vary", "").lower())
        md_score = 5 * int(rel_alternate) + 5 * int(negotiation) + 5 * int(rel_describedby)
        checks.append(_result("Markdown discovery and delivery", md_score, 15,
            "Markdown alternate, llms.txt discovery relation, and Accept negotiation checked",
            {"alternate_markdown_link": rel_alternate, "llms_describedby_link": rel_describedby,
             "accept_negotiation": negotiation, "html_response_rejected": md_html, "vary_accept": varies_accept, "fetch_error": md_error},
            "Advertise a Markdown alternate and llms.txt with link relations; support Accept: text/markdown and Vary: Accept."))

        valid_jsonld = 0
        for block in parser.jsonld_blocks:
            try: json.loads(block); valid_jsonld += 1
            except (ValueError, TypeError): pass
        types = sorted(set(parser.schema_types))
        jsonld_score = 5 * int(valid_jsonld > 0) + 5 * int(bool(types)) + 5 * int(parser.schema_org_context)
        checks.append(_result("JSON-LD structured data", jsonld_score, 15,
            f"{valid_jsonld}/{len(parser.jsonld_blocks)} valid JSON-LD blocks; types: {', '.join(types) or 'none detected'}",
            {"blocks": len(parser.jsonld_blocks), "valid_blocks": valid_jsonld, "schema_types": types,
             "schema_org_context": parser.schema_org_context},
            "Add valid schema.org JSON-LD that describes the organization, products, or page content."))

        og_count = sum(1 for x in parser.links if "og" in x)
        canonical = any("canonical" in x.get("rel", "").split() for x in parser.links)
        meta_score = 3 * int(bool(parser.title.strip())) + 3 * int(bool(parser.description.strip())) + 2 * int(og_count >= 2) + 2 * int(canonical)
        checks.append(_result("Page metadata", meta_score, 10, "Title, description, Open Graph, and canonical signals checked",
            {"title_present": bool(parser.title.strip()), "description_present": bool(parser.description.strip()),
             "open_graph_tags": og_count, "canonical": canonical},
            "Add missing title/description, useful Open Graph tags, and a canonical link where appropriate."))

        content_score = 5 * int(parser.initial_text >= 500) + 2 * int(parser.headings["h1"] == 1) + 1 * int(bool(parser.language)) + 2 * int(parser.image_count == parser.images_with_alt)
        checks.append(_result("Initial HTML and content structure", content_score, 10,
            f"{parser.initial_text} initial text chars; {parser.headings['h1']} H1; {parser.images_with_alt}/{parser.image_count} images have alt attributes",
            {"initial_text_chars": parser.initial_text, "headings": parser.headings,
             "language": parser.language or None, "images": parser.image_count, "images_with_alt": parser.images_with_alt,
             "note": "This measures initial HTML only; no browser JavaScript execution."},
            "Ensure important content is in initial HTML; use clear headings, declare language, and provide image alt text."))

        if probe_user_agents:
            probe_results = _live_agent_probes(client, str(page.url))
            counts = {key: sum(result["classification"] == key for result in probe_results)
                      for key in ("responded", "blocked_or_rate_limited", "server_error", "network_error", "http_error")}
            checks.append(CheckResult(
                "Live user-agent response probes (simulated, non-scoring)", 0, 0, "info",
                f"Sent {len(probe_results)} requests from this auditor's network; {counts['blocked_or_rate_limited']} returned 403/429",
                {"results": probe_results, "counts": counts,
                 "note": "User-Agent strings are simulated from this machine; results do not represent real crawler IPs, networks, or authentication contexts."},
                ["Treat 403/429 and server errors as leads for investigation, not proof of crawler behavior."]))

        security_headers = {"content-security-policy": page.headers.get("content-security-policy"), "strict-transport-security": page.headers.get("strict-transport-security"), "x-content-type-options": page.headers.get("x-content-type-options"), "referrer-policy": page.headers.get("referrer-policy")}
        security_score = sum(bool(value) for value in security_headers.values())
        checks.append(_result("Security headers (technical)", 0, 0, f"{security_score}/4 common security headers present", {"headers": security_headers}, "Consider a suitable Content-Security-Policy, HSTS on HTTPS, X-Content-Type-Options: nosniff, and Referrer-Policy."))

        total = sum(check.score for check in checks)
        maximum = sum(check.max_score for check in checks)
        pct = round(total * 100 / maximum) if maximum else 0
        grade = "A" if pct >= 90 else "B" if pct >= 80 else "C" if pct >= 70 else "D" if pct >= 60 else "F"
        return AuditReport(str(page.url), total, maximum, grade, checks)
