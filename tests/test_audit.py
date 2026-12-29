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
    def handler(request):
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
    assert 0 <= report.score <= report.max_score
    assert any(c.name == "robots.txt AI crawler policy" for c in report.checks)
    assert any(c.name == "Live user-agent response probes (simulated, non-scoring)" for c in report.checks)
    sampled = next(c for c in report.checks if c.name == "Sitemap page response sample (live, non-scoring)")
    assert sampled.details["checked"] == 1
    assert report.to_dict()["url"] == "https://example.com"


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
