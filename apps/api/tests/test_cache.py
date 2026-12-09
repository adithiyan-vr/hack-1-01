from app.cache import TTLCache


def test_ttl_cache_fresh_hit_and_expiry():
    now = [100.0]
    cache = TTLCache(time_fn=lambda: now[0])

    cache.set("k1", {"val": 42}, ttl_seconds=60.0)
    assert cache.get("k1") == {"val": 42}

    now[0] = 159.9
    assert cache.get("k1") == {"val": 42}

    now[0] = 160.1
    assert cache.get("k1") is None


def test_ttl_cache_stale_while_revalidate_fallback():
    now = [100.0]
    cache = TTLCache(time_fn=lambda: now[0])

    calls = [0]

    def ok_loader():
        calls[0] += 1
        return f"v{calls[0]}"

    val, stale, from_cache = cache.get_or_set("k", ttl_seconds=10.0, stale_ttl_seconds=100.0, loader=ok_loader)
    assert (val, stale, from_cache) == ("v1", False, False)

    # Inside fresh TTL -> cached hit
    now[0] = 105.0
    val, stale, from_cache = cache.get_or_set("k", ttl_seconds=10.0, stale_ttl_seconds=100.0, loader=ok_loader)
    assert (val, stale, from_cache) == ("v1", False, True)
    assert calls[0] == 1

    # Between fresh TTL and hard TTL, failing loader falls back to stale entry
    now[0] = 120.0

    def failing_loader():
        raise RuntimeError("upstream down")

    val, stale, from_cache = cache.get_or_set("k", ttl_seconds=10.0, stale_ttl_seconds=100.0, loader=failing_loader)
    assert (val, stale, from_cache) == ("v1", True, True)

    stats = cache.stats()
    assert stats["hits"] >= 1
    assert stats["stale_hits"] >= 1
