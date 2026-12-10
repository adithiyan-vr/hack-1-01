import html
import logging
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional
from urllib.parse import parse_qs, unquote, urlparse

import httpx
import yfinance as yf

from app.cache import app_cache
from app.config.settings import Settings, get_settings
from app.llm.keypool import KeyPool, KeyStatusError
from app.shield.scanner import scan_for_injection

logger = logging.getLogger(__name__)

_TAG_RE = re.compile(r"<[^>]+>")


def _clean_snippet(raw: str) -> str:
    txt = html.unescape(raw or "")
    txt = _TAG_RE.sub(" ", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    scan = scan_for_injection(txt)
    return scan.clean_text.strip()


def _fetch_tavily(query: str, settings: Settings, domains: Optional[List[str]] = None) -> List[Dict[str, str]]:
    keys = settings.tavily_keys
    if not keys:
        return []
    pool = KeyPool("TAVILY", keys=keys)
    try:
        def _search(api_key: str, _key_num: int) -> List[Dict[str, str]]:
            payload: Dict[str, object] = {
                "api_key": api_key,
                "query": query[:280],
                "topic": "news",
                "max_results": 5,
            }
            if domains:
                payload["include_domains"] = domains
            with httpx.Client(timeout=7.0) as client:
                resp = client.post("https://api.tavily.com/search", json=payload)
            if resp.status_code in (401, 429) or 500 <= resp.status_code < 600:
                raise KeyStatusError(resp.status_code)
            resp.raise_for_status()
            out: List[Dict[str, str]] = []
            for r in resp.json().get("results", []):
                title = _clean_snippet(str(r.get("title") or ""))
                url = str(r.get("url") or "").strip()
                content = _clean_snippet(str(r.get("content") or r.get("snippet") or ""))
                if title and url:
                    out.append(
                        {
                            "title": title,
                            "url": url,
                            "content": content[:500],
                            "platform": "Tavily",
                            "publisher": urlparse(url).netloc.replace("www.", ""),
                        }
                    )
            return out

        return pool.execute_with_failover(_search, max_attempts=3)
    except Exception as exc:
        logger.debug("Tavily search failed for query=%s: %s", query[:60], exc)
        return []


def _fetch_google_news_rss(query: str, max_results: int = 5) -> List[Dict[str, str]]:
    try:
        with httpx.Client(timeout=6.0, follow_redirects=True) as client:
            resp = client.get(
                "https://news.google.com/rss/search",
                params={"q": query[:200], "hl": "en-IN", "gl": "IN", "ceid": "IN:en"},
                headers={"User-Agent": "Mozilla/5.0 (compatible; SignalDesk/1.0)"},
            )
            resp.raise_for_status()
        root = ET.fromstring(resp.text)
        out: List[Dict[str, str]] = []
        for item in root.findall(".//item")[:max_results]:
            raw_title = _clean_snippet(item.findtext("title") or "")
            source_el = item.find("source")
            publisher = (source_el.text or "").strip() if source_el is not None else "Google News"
            pub_url = (source_el.get("url") or "").strip() if source_el is not None else ""
            article_link = (item.findtext("link") or "").strip()
            desc = _clean_snippet(item.findtext("description") or "")
            # Strip trailing " - Publisher" from Google News title if present
            if publisher and raw_title.endswith(f" - {publisher}"):
                raw_title = raw_title[: -(len(publisher) + 3)].strip()
            # Use publisher domain URL if article_link is opaque news.google.com redirect
            effective_url = pub_url or article_link
            if raw_title and effective_url:
                out.append(
                    {
                        "title": raw_title,
                        "url": effective_url,
                        "article_url": article_link or effective_url,
                        "content": desc[:500] or raw_title,
                        "platform": "Google News",
                        "publisher": publisher or urlparse(effective_url).netloc.replace("www.", ""),
                    }
                )
        return out
    except Exception as exc:
        logger.debug("Google News RSS failed for query=%s: %s", query[:60], exc)
        return []


def _fetch_bing_news_rss(query: str, max_results: int = 5) -> List[Dict[str, str]]:
    try:
        with httpx.Client(timeout=6.0, follow_redirects=True) as client:
            resp = client.get(
                "https://www.bing.com/news/search",
                params={"q": query[:200], "format": "rss", "mkt": "en-in"},
                headers={"User-Agent": "Mozilla/5.0 (compatible; SignalDesk/1.0)"},
            )
            resp.raise_for_status()
        root = ET.fromstring(resp.text)
        out: List[Dict[str, str]] = []
        for item in root.findall(".//item")[:max_results]:
            title = _clean_snippet(item.findtext("title") or "")
            raw_link = (item.findtext("link") or "").strip()
            parsed_qs = parse_qs(urlparse(raw_link).query)
            direct_url = unquote(parsed_qs.get("url", [raw_link])[0]).strip()
            desc = _clean_snippet(item.findtext("description") or "")
            domain = urlparse(direct_url).netloc.replace("www.", "")
            if title and direct_url:
                out.append(
                    {
                        "title": title,
                        "url": direct_url,
                        "article_url": direct_url,
                        "content": desc[:500] or title,
                        "platform": "Bing News",
                        "publisher": domain or "Bing News",
                    }
                )
        return out
    except Exception as exc:
        logger.debug("Bing News RSS failed for query=%s: %s", query[:60], exc)
        return []


def _fetch_yfinance_ticker_news(ticker: Optional[str], max_results: int = 4) -> List[Dict[str, str]]:
    if not ticker:
        return []
    try:
        raw_news = yf.Ticker(ticker).news or []
        out: List[Dict[str, str]] = []
        for entry in raw_news[:max_results]:
            content = entry.get("content") if isinstance(entry.get("content"), dict) else entry
            title = _clean_snippet(str(content.get("title") or entry.get("title") or ""))
            canonical = content.get("canonicalUrl") if isinstance(content.get("canonicalUrl"), dict) else {}
            click = content.get("clickThroughUrl") if isinstance(content.get("clickThroughUrl"), dict) else {}
            url = str(canonical.get("url") or click.get("url") or entry.get("link") or "").strip()
            provider = content.get("provider") if isinstance(content.get("provider"), dict) else {}
            publisher = str(provider.get("displayName") or entry.get("publisher") or "Yahoo Finance").strip()
            summary = _clean_snippet(str(content.get("summary") or content.get("description") or ""))
            if title and url:
                out.append(
                    {
                        "title": title,
                        "url": url,
                        "article_url": url,
                        "content": summary[:500] or title,
                        "platform": "Yahoo Finance",
                        "publisher": publisher,
                    }
                )
        return out
    except Exception as exc:
        logger.debug("yfinance ticker news failed for %s: %s", ticker, exc)
        return []


def cross_check_web_sources(
    query: str,
    *,
    ticker: Optional[str] = None,
    domains: Optional[List[str]] = None,
    settings: Optional[Settings] = None,
    max_results: int = 8,
) -> List[Dict[str, str]]:
    """
    Cross-check a company or claim across multiple live platforms:
    Tavily (if keyed) + Google News RSS + Bing News RSS + Yahoo Finance.
    """
    cfg = settings or get_settings()
    clean_q = re.sub(r"\s+", " ", (query or "").strip())
    if not clean_q:
        return []

    cache_key = f"web_crosscheck:{ticker or ''}:{clean_q.lower()}:{max_results}"
    cached = app_cache.get(cache_key)
    if isinstance(cached, list):
        return cached

    results: List[Dict[str, str]] = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        f_tav = pool.submit(_fetch_tavily, clean_q, cfg, domains)
        f_gn = pool.submit(_fetch_google_news_rss, clean_q, 5)
        f_bn = pool.submit(_fetch_bing_news_rss, clean_q, 5)
        f_yf = pool.submit(_fetch_yfinance_ticker_news, ticker, 4)

        for fut in (f_tav, f_gn, f_bn, f_yf):
            try:
                results.extend(fut.result(timeout=8.0))
            except Exception:
                continue

    deduped: List[Dict[str, str]] = []
    seen_titles = set()
    for item in results:
        norm_t = re.sub(r"[^a-z0-9]+", " ", item["title"].lower()).strip()
        if not norm_t or norm_t in seen_titles:
            continue
        seen_titles.add(norm_t)
        deduped.append(item)
        if len(deduped) >= max_results:
            break

    app_cache.set(cache_key, deduped, ttl_seconds=300.0)
    return deduped
