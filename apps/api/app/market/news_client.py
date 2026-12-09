import hashlib
import logging
import threading
import time
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx

from app.cache import app_cache
from app.config.settings import Settings, get_settings
from app.schemas import DataFreshnessMeta, MarketNewsResponse, NewsItem

logger = logging.getLogger(__name__)

NEWS_TTL_SECONDS = 600.0  # 10 min per ARCHITECTURE §5
NEWS_STALE_TTL_SECONDS = 3600.0


class _SimpleKeyPool:
    """Lightweight round-robin key pool with cooldown for Tavily when app.llm.keypool is absent."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._idx = 0
        self._cooling_until: Dict[str, float] = {}

    def next_key(self, keys: List[str]) -> Optional[Tuple[int, str]]:
        if not keys:
            return None
        now = time.monotonic()
        with self._lock:
            n = len(keys)
            for offset in range(n):
                pos = (self._idx + offset) % n
                candidate = keys[pos]
                if now >= self._cooling_until.get(candidate, 0.0):
                    self._idx = (pos + 1) % n
                    return pos + 1, candidate
        return None

    def mark_cooling(self, key: str, seconds: float) -> None:
        with self._lock:
            self._cooling_until[key] = time.monotonic() + seconds


_tavily_pool = _SimpleKeyPool()


def _source_from_url(url: str) -> str:
    host = urlparse(url).netloc.lower().replace("www.", "")
    mapping = {
        "livemint.com": "Mint",
        "economictimes.indiatimes.com": "Economic Times",
        "business-standard.com": "Business Standard",
        "moneycontrol.com": "Moneycontrol",
        "financialexpress.com": "Financial Express",
        "nseindia.com": "NSE India",
        "bseindia.com": "BSE India",
        "sebi.gov.in": "SEBI",
        "reuters.com": "Reuters",
        "bloomberg.com": "Bloomberg",
        "cnbctv18.com": "CNBC-TV18",
    }
    for domain, label in mapping.items():
        if domain in host:
            return label
    return host or "Market Wire"


def _fetch_tavily_news(limit: int, settings: Settings) -> List[NewsItem]:
    keys = settings.tavily_keys
    if not keys:
        return []

    max_attempts = min(3, len(keys))
    for _ in range(max_attempts):
        picked = _tavily_pool.next_key(keys)
        if not picked:
            break
        key_num, api_key = picked
        try:
            with httpx.Client(timeout=8.0) as client:
                resp = client.post(
                    "https://api.tavily.com/search",
                    json={
                        "api_key": api_key,
                        "query": "NIFTY 50 Indian stock market NSE Sensex RBI corporate earnings",
                        "topic": "news",
                        "max_results": max(limit, 8),
                        "include_domains": [
                            "livemint.com",
                            "economictimes.indiatimes.com",
                            "business-standard.com",
                            "moneycontrol.com",
                            "financialexpress.com",
                            "cnbctv18.com",
                            "nseindia.com",
                            "sebi.gov.in",
                        ],
                    },
                )
            if resp.status_code in (429, 500, 502, 503, 504):
                logger.warning("Tavily key#%d returned %s; cooling 60s", key_num, resp.status_code)
                _tavily_pool.mark_cooling(api_key, 60.0)
                continue
            if resp.status_code == 401:
                logger.warning("Tavily key#%d unauthorized; cooling 600s", key_num)
                _tavily_pool.mark_cooling(api_key, 600.0)
                continue
            resp.raise_for_status()
            payload = resp.json()
            results = payload.get("results", [])
            items: List[NewsItem] = []
            for r in results:
                url = r.get("url") or ""
                title = (r.get("title") or "").strip()
                if not title or not url:
                    continue
                pub = r.get("published_date") or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
                digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:10]
                summary = (r.get("content") or "").strip()
                if len(summary) > 220:
                    summary = summary[:217].rstrip() + "..."
                items.append(
                    NewsItem(
                        id=f"tav-{digest}",
                        title=title,
                        source=_source_from_url(url),
                        url=url,
                        published_at=pub,
                        summary=summary or None,
                    )
                )
            if items:
                return items[:limit]
        except Exception as exc:
            logger.warning("Tavily news fetch failed with key#%d: %s", key_num, exc)
            _tavily_pool.mark_cooling(api_key, 60.0)
    return []


def _fetch_yfinance_news(limit: int) -> List[NewsItem]:
    import yfinance as yf

    seeds = [
        ("^NSEI", None),
        ("RELIANCE.NS", "RELIANCE.NS"),
        ("HDFCBANK.NS", "HDFCBANK.NS"),
        ("INFY.NS", "INFY.NS"),
        ("TCS.NS", "TCS.NS"),
        ("ICICIBANK.NS", "ICICIBANK.NS"),
    ]
    seen_titles = set()
    items: List[NewsItem] = []

    for yf_symbol, tagged_ticker in seeds:
        try:
            raw_news = yf.Ticker(yf_symbol).news or []
            for entry in raw_news:
                content = entry.get("content") if isinstance(entry.get("content"), dict) else entry
                title = (content.get("title") or entry.get("title") or "").strip()
                if not title or title.lower() in seen_titles:
                    continue
                seen_titles.add(title.lower())

                canonical = content.get("canonicalUrl") if isinstance(content.get("canonicalUrl"), dict) else {}
                click_url = content.get("clickThroughUrl") if isinstance(content.get("clickThroughUrl"), dict) else {}
                url = (
                    canonical.get("url")
                    or click_url.get("url")
                    or entry.get("link")
                    or "https://finance.yahoo.com"
                )

                provider = content.get("provider") if isinstance(content.get("provider"), dict) else {}
                source = provider.get("displayName") or entry.get("publisher") or _source_from_url(url)

                pub_raw = content.get("pubDate") or entry.get("providerPublishTime")
                if isinstance(pub_raw, (int, float)):
                    pub_iso = datetime.fromtimestamp(pub_raw, tz=timezone.utc).isoformat().replace("+00:00", "Z")
                elif isinstance(pub_raw, str) and pub_raw:
                    pub_iso = pub_raw
                else:
                    pub_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

                summary = (content.get("summary") or content.get("description") or "").strip()
                if len(summary) > 220:
                    summary = summary[:217].rstrip() + "..."

                digest = hashlib.sha1(f"{title}:{url}".encode("utf-8")).hexdigest()[:10]
                items.append(
                    NewsItem(
                        id=f"yf-{digest}",
                        title=title,
                        source=source,
                        url=url,
                        published_at=pub_iso,
                        ticker=tagged_ticker,
                        summary=summary or None,
                    )
                )
                if len(items) >= max(limit, 8):
                    break
        except Exception as exc:
            logger.debug("yfinance news error for %s: %s", yf_symbol, exc)
        if len(items) >= max(limit, 8):
            break

    items.sort(key=lambda x: x.published_at, reverse=True)
    return items[:limit]


def get_market_news(
    limit: int = 6,
    snapshot_news: Optional[List[dict]] = None,
    settings: Optional[Settings] = None,
) -> MarketNewsResponse:
    """Return recent Indian market news via Tavily -> yfinance -> snapshot fallback."""
    cfg = settings or get_settings()
    bounded_limit = max(1, min(limit, 25))
    cache_key = f"market:news:{bounded_limit}"

    def _loader() -> Tuple[List[NewsItem], str, bool]:
        tav_items = _fetch_tavily_news(bounded_limit, cfg)
        if tav_items:
            return tav_items, "tavily", False

        yf_items = _fetch_yfinance_news(bounded_limit)
        if yf_items:
            return yf_items, "yfinance", False

        if snapshot_news:
            snap_items = [NewsItem(**item) for item in snapshot_news[:bounded_limit]]
            return snap_items, "snapshot", True

        return [], "unavailable", True

    cached_val, is_stale, from_cache = app_cache.get_or_set(
        cache_key,
        ttl_seconds=NEWS_TTL_SECONDS,
        stale_ttl_seconds=NEWS_STALE_TTL_SECONDS,
        loader=_loader,
    )
    items, source, source_stale = cached_val
    return MarketNewsResponse(
        items=items,
        meta=DataFreshnessMeta(
            source=source,
            as_of=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            stale=is_stale or source_stale,
            cached=from_cache,
        ),
    )
