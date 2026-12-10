import re
from dataclasses import dataclass, field
from typing import List, Set

_PROMO_PHRASES = (
    "guaranteed returns",
    "guaranteed return",
    "guaranteed",
    "multibagger",
    "sure shot",
    "sureshot",
    "100% return",
    "double your money",
    "risk-free",
    "risk free",
    "buy now",
    "operator",
    "insider tip",
    "whatsapp",
    "telegram",
    "jackpot call",
    "upper circuit",
)

_LOW_CRED_CUES = (
    "forwarded as received",
    "forward to all",
    "unconfirmed sources say",
    "new account",
    "paid channel",
    "vip group",
)


@dataclass
class HypeAnalysis:
    score: int
    signals: List[str] = field(default_factory=list)


def _shingles(text: str, k: int = 3) -> Set[tuple[str, ...]]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    if len(words) < k:
        return {tuple(words)} if words else set()
    return {tuple(words[i : i + k]) for i in range(len(words) - k + 1)}


def _jaccard(a: Set[tuple[str, ...]], b: Set[tuple[str, ...]]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def detect_hype(text: str) -> HypeAnalysis:
    """Detect coordinated hype signals: promo phrases, near-duplicate bursts, caps/exclamation spam."""
    raw = (text or "").strip()
    if not raw:
        return HypeAnalysis(score=0, signals=[])

    lowered = raw.lower()
    score = 0
    signals: List[str] = []

    promo_hits = [p for p in _PROMO_PHRASES if p in lowered]
    if promo_hits:
        score += min(55, 22 * len(promo_hits))
        signals.append(f"Promo/urgency phrases: {', '.join(promo_hits[:4])}")

    low_cred_hits = [c for c in _LOW_CRED_CUES if c in lowered]
    if low_cred_hits:
        score += 20
        signals.append(f"Low-credibility source cues: {', '.join(low_cred_hits[:3])}")

    # Near-duplicate detection across sentences/lines via 3-shingle Jaccard
    segments = [s.strip() for s in re.split(r"[\n.!?]+", raw) if len(s.strip()) >= 20]
    if len(segments) >= 2:
        shingle_sets = [_shingles(seg) for seg in segments[:20]]
        near_dups = 0
        for i in range(len(shingle_sets)):
            for j in range(i + 1, len(shingle_sets)):
                if _jaccard(shingle_sets[i], shingle_sets[j]) >= 0.55:
                    near_dups += 1
        if near_dups >= 1:
            score += min(30, 15 * near_dups)
            signals.append(f"Near-duplicate message burst detected ({near_dups} pair(s))")

    # Excessive exclamation / ALL CAPS burst
    excl_count = raw.count("!")
    caps_words = [w for w in re.findall(r"\b[A-Z]{4,}\b", raw) if w not in {"NIFTY", "SENSEX", "SEBI", "EBITDA", "ARPU"}]
    if excl_count >= 3 or len(caps_words) >= 4:
        score += 15
        signals.append("Punctuation/ALL-CAPS urgency burst")

    return HypeAnalysis(score=min(100, score), signals=signals)
