import json

import httpx
import pytest

from aiready_checker.audit import PageParser, audit


def test_page_parser_extracts_metadata_and_schema():
    parser = PageParser()
    parser.feed('<title>Hello</title><meta name="description" content="Desc"><h1>Hi</h1><script type="application/ld+json">{"@type":"Organization"}</script>')
    assert parser.title == "Hello"
    assert parser.description == "Desc"
    assert parser.headings["h1"] == 1
    assert len(parser.jsonld_blocks) == 1
    assert parser.schema_types == ["Organization"]


def test_invalid_url_rejected():
    with pytest.raises(ValueError):
        audit("example.com")


def test_audit_with_mock_transport(monkeypatch):
    request_encodings = []
    def handler(request):
        request_encodings.append(request.headers.get("accept-encoding"))
        path = request.url.path
        if path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        if path in ("/llms.txt", "/llms-full.txt"):
            return httpx.Response(404)
        if path == "/sitemap.xml":
            return httpx.Response(200, text='<urlset><url><loc>https://example.com/sampled</loc></url></urlset>')
        if request.headers.get("accept") == "text/markdown":
            return httpx.Response(200, text="# markdown", headers={"content-type": "text/markdown"})
        return httpx.Response(200, text='<html><head><title>Test</title><meta name="description" content="A test"><link rel="alternate" type="text/markdown" href="/index.md"></head><body><h1>Welcome</h1>' + "Useful content " * 50 + '</body></html>')

    original = httpx.Client.__init__
    def patched_init(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        original(self, *args, **kwargs)
    monkeypatch.setattr(httpx.Client, "__init__", patched_init)

    report = audit("https://example.com", probe_user_agents=True, sitemap_pages=1)
    assert report.max_score == 100
    assert report.score == 55
    assert {check.name: check.score for check in report.checks if check.max_score} == {
        "robots.txt AI crawler policy": 20,
        "XML sitemap": 10,
        "llms.txt knowledge file": 0,
        "Markdown discovery and delivery": 10,
        "JSON-LD structured data": 0,
        "Page metadata": 6,
        "Initial HTML and content structure": 9,
    }
    assert any(c.name == "robots.txt AI crawler policy" for c in report.checks)
    assert any(c.name == "Live user-agent response probes (simulated, non-scoring)" for c in report.checks)
    sampled = next(c for c in report.checks if c.name == "Sitemap page response sample (live, non-scoring)")
    assert sampled.details["checked"] == 1
    assert report.to_dict()["url"] == "https://example.com"
    assert request_encodings and all(value == "identity" for value in request_encodings)


def test_page_parser_collects_graph_schema_types_and_image_alt():
    parser = PageParser()
    parser.feed('<html lang="en"><img src="a.png" alt="A"><script type="application/ld+json">{"@graph":[{"@type":["Organization","LocalBusiness"]}]}</script></html>')
    assert parser.language == "en"
    assert (parser.image_count, parser.images_with_alt) == (1, 1)
    assert parser.schema_types == ["Organization", "LocalBusiness"]


def test_llms_facts_require_conventional_structure():
    from aiready_checker.audit import _llms_facts

    facts = _llms_facts('# Example\n> Summary\n\n## Pages\n- [Home](/): Main page')
    assert facts["h1"] is True
    assert facts["summary_blockquote"] is True
    assert facts["structured_links"] == 1
    assert facts["links"][0]["url"] == "/"


def test_robots_intent_groups_are_distinct():
    from aiready_checker.audit import AGENTS

    assert "GPTBot" in AGENTS["training"]
    assert "OAI-SearchBot" in AGENTS["search"]
    assert "ChatGPT-User" in AGENTS["user_fetch"]
    assert set(AGENTS["training"]).isdisjoint(AGENTS["search"])


def test_robots_explicit_agent_rules_are_reported_separately(monkeypatch):
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private\nUser-agent: OAI-SearchBot\nAllow: /private\n")
        if request.url.path == "/sitemap.xml":
            return httpx.Response(404)
        if request.headers.get("accept") == "text/markdown":
            return httpx.Response(200, text="page", headers={"content-type": "text/html"})
        return httpx.Response(200, text="<html><body>content</body></html>")

    original = httpx.Client.__init__
    def patched_init(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        original(self, *args, **kwargs)
    monkeypatch.setattr(httpx.Client, "__init__", patched_init)

    report = audit("https://example.com/private")
    robots = next(c for c in report.checks if c.name == "robots.txt AI crawler policy")
    assert robots.details["agents_by_intent"]["search"]["OAI-SearchBot"] is True
    assert robots.details["agents_by_intent"]["search"]["PerplexityBot"] is False
    assert robots.details["agents_by_intent"]["training"]["GPTBot"] is False


def test_llms_link_targets_are_checked_only_same_origin(monkeypatch):
    requested = []
    def handler(request):
        requested.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.path == "/llms.txt":
            return httpx.Response(200, text="# Example\n> Summary\n\n## Pages\n- [Home](/home): Main page\n- [Other](https://other.example/page): external")
        if request.url.path == "/home":
            return httpx.Response(302, headers={"location": "https://other.example/redirected"})
        if request.url.path == "/sitemap.xml":
            return httpx.Response(404)
        if request.headers.get("accept") == "text/markdown":
            return httpx.Response(200, text="html", headers={"content-type": "text/html"})
        return httpx.Response(200, text="<html><body>content</body></html>")

    original = httpx.Client.__init__
    def patched_init(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        original(self, *args, **kwargs)
    monkeypatch.setattr(httpx.Client, "__init__", patched_init)

    report = audit("https://example.com")
    llms = next(c for c in report.checks if c.name == "llms.txt knowledge file")
    assert llms.details["same_origin_links_checked"] == 1
    assert llms.details["same_origin_links"][0]["ok"] is False
    assert llms.details["same_origin_links"][0]["redirect_location"] == "https://other.example/redirected"
    assert not any("other.example" in target for target in requested)


def test_public_url_rejects_local_and_reserved_addresses(monkeypatch):
    import socket
    from aiready_checker.audit import _public_url

    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(None, None, None, None, ("127.0.0.1", 80))])
    with pytest.raises(ValueError, match="non-public"):
        _public_url("http://private.example/")
    with pytest.raises(ValueError, match="non-public"):
        _public_url("http://169.254.1.2/")


def test_redirect_to_external_is_not_followed(monkeypatch):
    from aiready_checker.audit import _fetch

    requested = []
    def handler(request):
        requested.append(str(request.url))
        return httpx.Response(302, headers={"location": "http://127.0.0.1/admin"})
    client = httpx.Client(transport=httpx.MockTransport(handler))
    response, error = _fetch(client, "https://example.com/start")
    client.close()
    assert response is not None and response.status_code == 302
    assert len(requested) == 1


def test_sitemap_validation_rejects_malformed_and_entities():
    from aiready_checker.audit import _sitemap

    assert not _sitemap("<urlset><url></urlset>")["valid"]
    assert not _sitemap('<!DOCTYPE x [<!ENTITY e "boom">]><urlset>&e;</urlset>')["valid"]
    parsed = _sitemap('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://example.com/a</loc></url></urlset>')
    assert parsed["valid"] and parsed["urls"] == ["https://example.com/a"]


def test_cli_fail_under_range(monkeypatch):
    from aiready_checker.cli import main

    monkeypatch.setattr("sys.argv", ["aiready-checker", "https://example.com", "--fail-under", "101"])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2


def test_network_backend_pins_resolved_public_ip(monkeypatch):
    import socket
    import httpcore
    from aiready_checker.audit import _PublicNetworkBackend

    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(None, None, None, None, ("93.184.216.34", 443))])
    observed = []
    monkeypatch.setattr(httpcore.SyncBackend, "connect_tcp", lambda self, host, port, *a, **k: observed.append((host, port)) or object())
    _PublicNetworkBackend().connect_tcp("sample.example", 443)
    assert observed == [("93.184.216.34", 443)]


def test_network_backend_blocks_mixed_public_private_dns(monkeypatch):
    import socket
    from aiready_checker.audit import _PublicNetworkBackend

    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [
        (None, None, None, None, ("93.184.216.34", 443)),
        (None, None, None, None, ("10.0.0.2", 443)),
    ])
    with pytest.raises(ValueError, match="non-public"):
        _PublicNetworkBackend().connect_tcp("rebinding.example", 443)


def test_live_agent_probes_are_simulated_and_report_http_statuses(monkeypatch):
    import importlib
    module = importlib.import_module("aiready_checker.audit")
    AGENTS, _live_agent_probes = module.AGENTS, module._live_agent_probes
    monkeypatch.setattr(module, "_public_url", lambda url: None)
    seen = []
    def handler(request):
        agent = request.headers["user-agent"]
        seen.append(agent)
        return httpx.Response(403 if agent == "GPTBot" else 200)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    results = _live_agent_probes(client, "https://example.com/")
    client.close()
    assert len(seen) == sum(map(len, AGENTS.values()))
    gpt = next(result for result in results if result["agent"] == "GPTBot")
    assert gpt["classification"] == "blocked_or_rate_limited"
    assert gpt["status"] == 403


def test_sitemap_page_probes_are_same_origin_deduplicated_and_bounded(monkeypatch):
    import importlib
    module = importlib.import_module("aiready_checker.audit")
    _sitemap_page_probes = module._sitemap_page_probes
    monkeypatch.setattr(module, "_public_url", lambda url: None)
    requested = []
    def handler(request):
        requested.append(str(request.url))
        return httpx.Response(200, headers={"content-type": "text/html"})
    client = httpx.Client(transport=httpx.MockTransport(handler))
    result = _sitemap_page_probes(client, [
        "https://example.com/a", "https://example.com/a",
        "https://external.example/b", "https://example.com/c",
    ], "example.com", 1)
    client.close()
    assert requested == ["https://example.com/a"]
    assert result[0]["status"] == 200


def test_sitemap_page_limit_is_bounded():
    from aiready_checker.audit import audit

    with pytest.raises(ValueError, match="between 0 and 50"):
        audit("invalid", sitemap_pages=51)


def test_package_version_matches_installed_metadata():
    from importlib.metadata import version
    from aiready_checker import __version__

    assert __version__ == version("aiready-checker")


def test_parser_ignores_script_style_and_noscript_text_but_keeps_jsonld():
    parser = PageParser()
    parser.feed('<script>"fake content " * 1000</script><style>lots of css text</style><noscript>fallback words</noscript><script type="application/ld+json">{"@context":"https://schema.org","@type":"Organization"}</script><p>Visible</p>')
    assert parser.initial_text == len("Visible")
    assert parser.schema_types == ["Organization"]
    assert parser.schema_org_context is True


def test_cross_host_main_redirect_is_followed_safely_and_audits_final_host(monkeypatch):
    requested_hosts = []
    def handler(request):
        requested_hosts.append(request.url.host)
        if request.url.host == "example.com" and request.url.path == "/":
            return httpx.Response(301, headers={"location": "https://www.example.com/"})
        if request.url.path == "/robots.txt": return httpx.Response(503)
        if request.url.path in ("/sitemap.xml", "/llms.txt", "/llms-full.txt"): return httpx.Response(404)
        if request.headers.get("accept") == "text/markdown":
            return httpx.Response(200, text="<html>not markdown</html>", headers={"content-type": "text/html"})
        return httpx.Response(200, text="<html><body><script>" + "x" * 1600 + "</script></body></html>", headers={"content-type": "text/html"})

    original = httpx.Client.__init__
    def patched_init(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        original(self, *args, **kwargs)
    monkeypatch.setattr(httpx.Client, "__init__", patched_init)
    report = audit("https://example.com/")
    assert report.url == "https://www.example.com/"
    assert "www.example.com" in requested_hosts
    robots = next(c for c in report.checks if c.name == "robots.txt AI crawler policy")
    assert robots.details["state"] == "unreachable_5xx"
    assert "HTTP 503" in robots.summary and "complete disallow" in robots.summary
    markdown = next(c for c in report.checks if c.name == "Markdown discovery and delivery")
    assert markdown.details["html_response_rejected"] is True
    content = next(c for c in report.checks if c.name == "Initial HTML and content structure")
    assert content.details["initial_text_chars"] < 100


def test_html_fallback_is_not_counted_as_llms_txt(monkeypatch):
    def handler(request):
        if request.url.path == "/":
            return httpx.Response(200, text="<html><body>Page</body></html>", headers={"content-type": "text/html"})
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="<html><body>User-agent: * Allow: /</body></html>", headers={"content-type": "text/html"})
        if request.url.path == "/sitemap.xml": return httpx.Response(404)
        if request.headers.get("accept") == "text/markdown":
            return httpx.Response(200, text="# page", headers={"content-type": "text/markdown"})
        return httpx.Response(200, text="<html><body>Not found</body></html>", headers={"content-type": "text/html"})

    original = httpx.Client.__init__
    def patched_init(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        original(self, *args, **kwargs)
    monkeypatch.setattr(httpx.Client, "__init__", patched_init)
    report = audit("https://example.com/")
    robots = next(c for c in report.checks if c.name == "robots.txt AI crawler policy")
    assert robots.details["state"] == "invalid_html" and robots.score == 0
    llms = next(c for c in report.checks if c.name == "llms.txt knowledge file")
    assert llms.details["present"] is False and llms.score == 0
    assert llms.details["fetch_errors"]["/llms.txt"] == "HTML response rejected"


def test_jsonld_score_distinguishes_schema_context():
    no_context = PageParser()
    no_context.feed('<script type="application/ld+json">{"@type":"Organization"}</script>')
    with_context = PageParser()
    with_context.feed('<script type="application/ld+json">{"@context":"https://schema.org","@type":"Organization"}</script>')
    assert 5 + 5 * bool(no_context.schema_types) + 5 * no_context.schema_org_context == 10
    assert 5 + 5 * bool(with_context.schema_types) + 5 * with_context.schema_org_context == 15


def test_public_network_backend_falls_back_to_next_public_address(monkeypatch):
    import socket
    import httpcore
    from aiready_checker.audit import _PublicNetworkBackend

    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [
        (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2606:4700:4700::1111", 443, 0, 0)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443)),
    ])
    attempted = []
    def dial(self, host, port, *args, **kwargs):
        attempted.append(host)
        if ":" in host: raise httpcore.ConnectError("unavailable IPv6")
        return "connected"
    monkeypatch.setattr(httpcore.SyncBackend, "connect_tcp", dial)
    assert _PublicNetworkBackend().connect_tcp("dualstack.example", 443) == "connected"
    assert attempted == ["2606:4700:4700::1111", "93.184.216.34"]


def test_fetch_enforces_response_size_limit():
    from aiready_checker.audit import _fetch

    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=b"12345")))
    response, error = _fetch(client, "https://example.com/", max_bytes=3)
    client.close()
    assert response is None and "3-byte limit" in error


@pytest.fixture(autouse=True)
def public_dns_stub(monkeypatch):
    import socket

    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, **kwargs: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))
    ])


def test_audit_jsonld_points_require_distinct_evidence(monkeypatch):
    def handler(request):
        if request.url.path == "/":
            context = '"@context":"https://schema.org",' if request.url.params.get("schema") == "yes" else ""
            return httpx.Response(200, text=f'<html><body><script type="application/ld+json">{{{context}"@type":"Organization"}}</script></body></html>', headers={"content-type": "text/html"})
        if request.url.path in ("/robots.txt", "/sitemap.xml", "/llms.txt", "/llms-full.txt"):
            return httpx.Response(404)
        return httpx.Response(200, text="<html></html>", headers={"content-type": "text/html"})

    original = httpx.Client.__init__
    def patched_init(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        original(self, *args, **kwargs)
    monkeypatch.setattr(httpx.Client, "__init__", patched_init)
    without_context = audit("https://example.com/?schema=no")
    with_context = audit("https://example.com/?schema=yes")
    check_without = next(c for c in without_context.checks if c.name == "JSON-LD structured data")
    check_with = next(c for c in with_context.checks if c.name == "JSON-LD structured data")
    assert check_without.score == 10
    assert check_with.score == 15


def test_cli_human_output_and_success_exit(monkeypatch, capsys):
    import sys
    from aiready_checker.cli import main
    from aiready_checker.models import AuditReport

    monkeypatch.setattr("aiready_checker.cli.audit", lambda url, **kwargs: AuditReport(url, 75, 100, "C", []))
    monkeypatch.setattr(sys, "argv", ["aiready-checker", "https://example.com", "--fail-under", "75"])
    main()
    output = capsys.readouterr().out
    assert "AI readiness: https://example.com" in output
    assert "Score: 75/100 (grade C)" in output


def test_cli_json_output(monkeypatch, capsys):
    import sys
    from aiready_checker.cli import main
    from aiready_checker.models import AuditReport

    monkeypatch.setattr("aiready_checker.cli.audit", lambda url, **kwargs: AuditReport(url, 75, 100, "C", []))
    monkeypatch.setattr(sys, "argv", ["aiready-checker", "https://example.com", "--json"])
    main()
    data = json.loads(capsys.readouterr().out)
    assert data["url"] == "https://example.com"
    assert data["score"] == 75 and data["max_score"] == 100


def test_cli_fail_under_nonzero_exit(monkeypatch):
    import sys
    from aiready_checker.cli import main
    from aiready_checker.models import AuditReport

    monkeypatch.setattr("aiready_checker.cli.audit", lambda url, **kwargs: AuditReport(url, 74, 100, "C", []))
    monkeypatch.setattr(sys, "argv", ["aiready-checker", "https://example.com", "--fail-under", "75"])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 1


def test_cli_audit_error_exits_two(monkeypatch, capsys):
    import sys
    from aiready_checker.cli import main

    def fail(url, **kwargs):
        raise RuntimeError("fixture failure")
    monkeypatch.setattr("aiready_checker.cli.audit", fail)
    monkeypatch.setattr(sys, "argv", ["aiready-checker", "https://example.com"])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2
    assert "fixture failure" in capsys.readouterr().err
