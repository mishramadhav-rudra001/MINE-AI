"""Free DuckDuckGo HTML/Instant search and optional Tavily API search adapters."""

from __future__ import annotations

import html
import re
from urllib.parse import parse_qs, unquote, urlparse

import httpx

from config.settings import CredentialStore
from providers.base import BaseSearchProvider, ProviderError


class DuckDuckGoSearchProvider(BaseSearchProvider):
    """Zero-key web search using DuckDuckGo HTML lite endpoint."""

    name = "duckduckgo"

    async def search(self, query: str, max_results: int = 5) -> list[dict[str, str]]:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
            resp = await client.post(
                "https://html.duckduckgo.com/html/",
                data={"q": query},
                headers=headers,
            )
        if resp.status_code >= 400:
            raise ProviderError(f"DuckDuckGo search failed ({resp.status_code}).")

        body = resp.text
        results: list[dict[str, str]] = []
        link_pat = re.compile(
            r'<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.S
        )
        snip_pat = re.compile(
            r'<a[^>]*class="result__snippet"[^>]*>(.*?)</a>|<div[^>]*class="result__snippet"[^>]*>(.*?)</div>',
            re.S,
        )
        links = link_pat.findall(body)
        snippets = snip_pat.findall(body)

        for idx, (raw_href, raw_title) in enumerate(links[:max_results]):
            title = re.sub(r"<[^>]+>", "", html.unescape(raw_title)).strip()
            href = html.unescape(raw_href)
            if "uddg=" in href:
                parsed = parse_qs(urlparse(href).query)
                if "uddg" in parsed:
                    href = unquote(parsed["uddg"][0])
            snippet = ""
            if idx < len(snippets):
                raw_s = snippets[idx][0] or snippets[idx][1]
                snippet = re.sub(r"<[^>]+>", "", html.unescape(raw_s)).strip()
            results.append({"title": title, "url": href, "snippet": snippet})
        return results


class TavilySearchProvider(BaseSearchProvider):
    """Optional Tavily Search API adapter when TAVILY_API_KEY is configured."""

    name = "tavily"

    async def search(self, query: str, max_results: int = 5) -> list[dict[str, str]]:
        api_key = CredentialStore.get_key("tavily")
        if not api_key:
            raise ProviderError("Tavily API key not configured.")
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                "https://api.tavily.com/search",
                json={"api_key": api_key, "query": query, "max_results": max_results},
            )
        if resp.status_code >= 400:
            raise ProviderError(f"Tavily search error ({resp.status_code}).")
        data = resp.json()
        return [
            {
                "title": str(item.get("title", "")),
                "url": str(item.get("url", "")),
                "snippet": str(item.get("content", "")),
            }
            for item in (data.get("results") or [])[:max_results]
        ]
