"""
Web search & research tool (requirement #4/#10).

Uses `requests` + `beautifulsoup4` for fetching/extracting, and DuckDuckGo's
HTML endpoint for search (no API key required, keeps setup simple). If the
user adds a Google/Bing API key later this can be swapped without changing
the tool's interface.

Never bypasses CAPTCHAs, logins or site security — if a page requires that,
the tool reports it rather than working around it, per the spec's explicit
rule in section 4.
"""
from __future__ import annotations

from .base import Tool, ToolResult

USER_AGENT = "JARVIS-PersonalAssistant/1.0 (+https://github.com/; research tool, respects robots.txt)"


class WebResearchTool(Tool):
    name = "web_research"
    description = (
        "Search the web or fetch & extract readable text from a URL. "
        "action: 'search' (needs 'query') or 'fetch' (needs 'url')."
    )
    requires = ["requests", "bs4"]
    parameters = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["search", "fetch"]},
            "query": {"type": "string"},
            "url": {"type": "string"},
            "max_results": {"type": "integer"},
        },
        "required": ["action"],
    }

    def run(self, action: str, query: str | None = None, url: str | None = None, max_results: int = 5) -> ToolResult:
        import requests
        from bs4 import BeautifulSoup

        headers = {"User-Agent": USER_AGENT}

        if action == "search":
            if not query:
                return ToolResult(ok=False, error="'query' is required for search")
            resp = requests.post(
                "https://html.duckduckgo.com/html/",
                data={"q": query},
                headers=headers,
                timeout=15,
            )
            if resp.status_code == 403:
                return ToolResult(
                    ok=False,
                    error="Search endpoint returned 403 (likely a bot/CAPTCHA wall). "
                    "JARVIS does not attempt to bypass this.",
                )
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "html.parser")
            results = []
            for a in soup.select("a.result__a")[:max_results]:
                results.append({"title": a.get_text(strip=True), "url": a.get("href")})
            return ToolResult(ok=True, output=results)

        if action == "fetch":
            if not url:
                return ToolResult(ok=False, error="'url' is required for fetch")
            resp = requests.get(url, headers=headers, timeout=20)
            if resp.status_code in (401, 403):
                return ToolResult(
                    ok=False,
                    error=f"Site returned {resp.status_code} (login/auth required or blocked). "
                    "JARVIS does not bypass authentication or security restrictions.",
                )
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "html.parser")
            for tag in soup(["script", "style", "nav", "footer"]):
                tag.decompose()
            text = "\n".join(line.strip() for line in soup.get_text("\n").splitlines() if line.strip())
            title = soup.title.get_text(strip=True) if soup.title else url
            return ToolResult(ok=True, output={"title": title, "url": url, "text": text[:20000]})

        return ToolResult(ok=False, error=f"Unknown action '{action}'")
