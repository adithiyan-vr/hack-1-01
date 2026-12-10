import logging
import re
from typing import Dict, List, Literal, Optional, Tuple

import httpx
from pydantic import BaseModel

from app.cache import app_cache
from app.citations.verifier import extract_numbers
from app.config.settings import Settings, get_settings
from app.db.client import get_supabase_client
from app.guardrails.guard import enforce_guardrails
from app.llm.client import OpenAIClient, get_openai_client, log_ai_activity

logger = logging.getLogger(__name__)

SupportedLanguage = Literal["en", "hi", "ml"]

_NUMBER_TOKEN_RE = re.compile(r"[+-]?(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?%?")
_PROTECTED_TOKEN_RE = re.compile(
    r"(?:[A-Z0-9&-]{2,}\.(?:NS|BO)|[₹$]\s?[+-]?(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?%?|[+-]?(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?%?)"
)

_BUILTIN_GLOSSARY: Dict[str, Dict[str, str]] = {
    "p/e ratio": {
        "en": "Price divided by yearly profit per share. Higher can mean the market expects growth, or that the stock is expensive.",
        "hi": "शेयर की कीमत को प्रति शेयर सालाना मुनाफे से भाग देने पर P/E अनुपात मिलता है। यह बताता है कि बाजार मुनाफे के मुकाबले कितनी कीमत दे रहा है।",
        "ml": "ഓഹരി വിലയെ വാർഷിക പ്രതിശീർഷ ലാഭം കൊണ്ട് ഹരിച്ചാൽ ലഭിക്കുന്നതാണ് P/E അനുപാതം.",
    },
    "drawdown": {
        "en": "How far your portfolio has fallen from its highest value.",
        "hi": "आपका पोर्टफोलियो अपने उच्चतम स्तर से कितना नीचे गिरा है, इसे ड्रॉडाउन कहते हैं।",
        "ml": "നിങ്ങളുടെ പോർട്ട്‌ഫോളിയോ അതിന്റെ ഉയർന്ന മൂല്യത്തിൽ നിന്ന് എത്രത്തോളം താഴ്ന്നു എന്നതാണ് ഡ്രോഡൗൺ.",
    },
    "beta": {
        "en": "How strongly a stock moves compared with the market. Above 1 means it swings more.",
        "hi": "बाजार के मुकाबले कोई शेयर कितना ज्यादा या कम हिलता है। 1 से अधिक बीटा का मतलब ज्यादा उतार-चढ़ाव है।",
        "ml": "വിപണിയുമായി താരതമ്യപ്പെടുത്തുമ്പോൾ ഒരു ഓഹരി എത്രത്തോളം ചലിക്കുന്നു എന്നതിന്റെ അളവാണ് ബീറ്റ.",
    },
    "brier score": {
        "en": "Measures forecast probability accuracy from 0 (perfect) to 1 (worst). Lower than the base rate is better.",
        "hi": "ब्रायर स्कोर मॉडल के अनुमान की सटीकता मापता है (0 सबसे बेहतर, 1 सबसे खराब)। कम स्कोर बेहतर होता है।",
        "ml": "പ്രവചന സാധ്യതയുടെ കൃത്യത അളക്കുന്ന സൂചികയാണ് ബ്രയർ സ്കോർ (0 ഏറ്റവും മികച്ചത്).",
    },
    "hhi": {
        "en": "Herfindahl-Hirschman Index measuring portfolio concentration from 0 to 1. Lower means better diversification.",
        "hi": "HHI आपके पोर्टफोलियो में एकाग्रता (कंसंट्रेशन) मापता है। कम HHI बेहतर विविधता दिखाता है।",
        "ml": "പോർട്ട്‌ഫോളിയോ കേന്ദ്രീകരണം അളക്കുന്ന സൂചികയാണ് HHI. കുറഞ്ഞ HHI മികച്ച വൈവിധ്യത്തെ സൂചിപ്പിക്കുന്നു.",
    },
    "citation score": {
        "en": "Percentage of claims in an AI report verified verbatim or mathematically against stored primary sources.",
        "hi": "AI रिपोर्ट के उन दावों का प्रतिशत जिन्हें मूल स्रोतों या गणित से सत्यापित किया गया है।",
        "ml": "അടിസ്ഥാന രേഖകളുമായി ഒത്തുനോക്കി സ്ഥിരീകരിച്ച AI റിപ്പോർട്ട് അവകാശവാദങ്ങളുടെ ശതമാനമാണിത്.",
    },
    "volatility": {
        "en": "How sharply a stock or portfolio price swings up and down over a year.",
        "hi": "एक वर्ष में किसी शेयर या पोर्टफोलियो की कीमत में होने वाले उतार-चढ़ाव की तीव्रता।",
        "ml": "ഒരു വർഷത്തിനുള്ളിൽ ഓഹരി വിലയിൽ ഉണ്ടാകുന്ന ചാഞ്ചാട്ടത്തിന്റെ അളവാണ് വോളറ്റിലിറ്റി.",
    },
    "repo rate": {
        "en": "The interest rate at which the RBI lends short-term funds to commercial banks.",
        "hi": "वह ब्याज दर जिस पर भारतीय रिजर्व बैंक (RBI) वाणिज्यिक बैंकों को अल्पकालिक कर्ज देता है।",
        "ml": "വാണിജ്യ ബാങ്കുകൾക്ക് റിസർവ് ബാങ്ക് (RBI) ഹ്രസ്വകാല വായ്പ നൽകുന്ന പലിശ നിരക്കാണ് റിപ്പോ നിരക്ക്.",
    },
}

_JARGON_REPLACEMENTS_EN: List[Tuple[str, str]] = [
    (r"\bEBITDA\b", "operating profit before interest, tax, and depreciation (EBITDA)"),
    (r"\bARPU\b", "average revenue per user (ARPU)"),
    (r"\bNIM\b", "net interest margin (NIM)"),
    (r"\bCASA\b", "low-cost current and savings deposits (CASA)"),
    (r"\bHHI\b", "concentration index (HHI)"),
    (r"\bbps\b", "basis points (0.01% each)"),
    (r"\bYoY\b", "year-on-year"),
]


class ExplainResponse(BaseModel):
    original_text: str
    explained_text: str
    language: SupportedLanguage
    level: Literal["new"] = "new"
    preserved_numbers: List[str]
    cached: bool = False


class ExplainBatchResponse(BaseModel):
    language: SupportedLanguage
    translations: List[str]
    cached_count: int = 0


class GlossaryEntry(BaseModel):
    term: str
    lang: SupportedLanguage
    definition: str


def _extract_number_strings(text: str) -> List[str]:
    return _NUMBER_TOKEN_RE.findall(text or "")


def _normalize_for_num_check(text: str) -> str:
    # Normalize hyphenated numbers like "20-day" or "1-year" so translated "20 दिन" matches consistently
    return re.sub(r"(?<=\d)-(?=[A-Za-z])", " ", text or "")


def numbers_preserved(original: str, candidate: str) -> bool:
    """Verify every number in original appears in candidate and no extra numeric metrics were invented."""
    orig_nums = extract_numbers(_normalize_for_num_check(original))
    cand_nums = extract_numbers(_normalize_for_num_check(candidate))
    if not orig_nums:
        return len(cand_nums) == 0

    for o in orig_nums:
        if not any(abs(o - c) <= max(0.001 * abs(o), 1e-6) for c in cand_nums):
            return False

    # Also ensure candidate does not hallucinate brand-new numbers absent from original
    for c in cand_nums:
        if not any(abs(o - c) <= max(0.001 * abs(o), 1e-6) for o in orig_nums):
            return False
    return True


def _translate_via_web(text: str, target_lang: Literal["hi", "ml"]) -> Optional[str]:
    """Translate text into Hindi or Malayalam while strictly preserving tickers and numbers."""
    if not text.strip():
        return None

    tokens: List[str] = []

    def _stash(match: re.Match) -> str:
        idx = len(tokens)
        tokens.append(match.group(0))
        return f"__SIGTOK{idx}__"

    protected = _PROTECTED_TOKEN_RE.sub(_stash, text)
    try:
        with httpx.Client(timeout=6.0) as client:
            resp = client.get(
                "https://translate.googleapis.com/translate_a/single",
                params={
                    "client": "gtx",
                    "sl": "en",
                    "tl": target_lang,
                    "dt": "t",
                    "q": protected[:2000],
                },
            )
            resp.raise_for_status()
            data = resp.json()
        segments = data[0] if isinstance(data, list) and data else []
        translated = "".join(str(seg[0]) for seg in segments if isinstance(seg, list) and seg and seg[0])
        if not translated.strip():
            return None

        for idx, tok in enumerate(tokens):
            translated = re.sub(
                rf"__\s*SIGTOK\s*{idx}\s*__",
                lambda _m, t=tok: t,
                translated,
                flags=re.IGNORECASE,
            )
        return translated.strip()
    except Exception as exc:
        logger.debug("Web translation fallback failed (%s): %s", target_lang, exc)
        return None


def _deterministic_explain(text: str, language: SupportedLanguage) -> str:
    simplified = text.strip()
    for pat, repl in _JARGON_REPLACEMENTS_EN:
        simplified = re.sub(pat, repl, simplified)

    if language in ("hi", "ml"):
        translated = _translate_via_web(simplified, language)
        if translated and numbers_preserved(text, translated):
            return translated

        # Offline phrase fallback when translation network is unreachable
        offline_map = {
            "hi": [
                (r"\brevenue\b", "राजस्व"),
                (r"\bprofit\b", "मुनाफा"),
                (r"\bgrowth\b", "वृद्धि"),
                (r"\bvolatility\b", "अस्थिरता"),
                (r"\bportfolio\b", "पोर्टफोलियो"),
                (r"\bdrawdown\b", "गिरावट (ड्रॉडाउन)"),
                (r"\bprobability\b", "संभावना"),
                (r"\bstance\b", "रुख"),
                (r"\bfavourable\b", "अनुकूल"),
                (r"\bunfavourable\b", "प्रतिकूल"),
                (r"\bmixed\b", "मिश्रित"),
                (r"\bverified\b", "सत्यापित"),
                (r"\bunverified\b", "असत्यापित"),
                (r"\brisk\b", "जोखिम"),
            ],
            "ml": [
                (r"\brevenue\b", "വരുമാനം"),
                (r"\bprofit\b", "ലാഭം"),
                (r"\bgrowth\b", "വളർച്ച"),
                (r"\bvolatility\b", "ചാഞ്ചാട്ടം"),
                (r"\bportfolio\b", "പോർട്ട്‌ഫോളിയോ"),
                (r"\bdrawdown\b", "ഇടിവ്"),
                (r"\bprobability\b", "സാധ്യത"),
                (r"\bstance\b", "നിലപാട്"),
                (r"\bverified\b", "സ്ഥിരീകരിച്ചത്"),
                (r"\bunverified\b", "സ്ഥിരീകരിക്കാത്തത്"),
                (r"\brisk\b", "അപകടസാധ്യത"),
            ],
        }
        localized = simplified
        for pat, repl in offline_map[language]:
            localized = re.sub(pat, repl, localized, flags=re.IGNORECASE)
        if language == "hi":
            return f"सरल व्याख्या: {localized} (सभी आंकड़े मूल स्रोत से यथावत रखे गए हैं।)"
        return f"ലളിതമായ വിശദീകരണം: {localized} (എല്ലാ സംഖ്യകളും മാറ്റമില്ലാതെ നിലനിർത്തിയിരിക്കുന്നു.)"

    return f"In plain terms: {simplified}"


class ExplainerAgent:
    """Translates financial jargon to plain English, Hindi, or Malayalam with strict number preservation."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        llm_client: Optional[OpenAIClient] = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._llm = llm_client or get_openai_client(self._settings)

    def explain(
        self,
        *,
        text: str,
        language: SupportedLanguage = "en",
        user_id: Optional[str] = None,
        request_id: Optional[str] = None,
    ) -> ExplainResponse:
        cleaned = (text or "").strip()
        preserved = _extract_number_strings(cleaned)
        cache_key = f"explain:{language}:{hash(cleaned)}"
        cached_val = app_cache.get(cache_key)
        if isinstance(cached_val, str):
            return ExplainResponse(
                original_text=cleaned,
                explained_text=cached_val,
                language=language,
                level="new",
                preserved_numbers=preserved,
                cached=True,
            )

        lang_name = {"en": "simple English", "hi": "Hindi (Devanagari script)", "ml": "Malayalam script"}[language]
        orig_nums = extract_numbers(cleaned)
        final_text = ""

        if self._llm.is_configured:
            try:
                res = self._llm.generate_text(
                    system_prompt=(
                        f"You are an educational financial explainer for first-time Indian investors. "
                        f"Rewrite the input in {lang_name} for a beginner ('Explain like I'm new'). "
                        f"STRICT RULES: 1) Do NOT add any new facts. 2) Preserve EVERY number exactly as given "
                        f"(use Western digits 0-9 for numbers so figures remain exact). "
                        f"3) Give NO investment advice or buy/sell recommendations."
                    ),
                    user_prompt=cleaned[:2000],
                    tier="fast",
                    temperature=0.0,
                    agent_name="explainer",
                )
                candidate = str(res.data or "").strip()
                if candidate and numbers_preserved(cleaned, candidate):
                    guarded = enforce_guardrails(
                        candidate,
                        allowed_numbers=orig_nums,
                        agent_name="explainer",
                        user_id=user_id,
                        request_id=request_id,
                    )
                    if guarded.passed:
                        final_text = guarded.text
                        log_ai_activity(
                            agent="explainer",
                            action="explain_text",
                            model=res.model,
                            summary=f"Explained {len(cleaned)} chars in {language} (numbers preserved: {len(preserved)})",
                            user_id=user_id,
                            request_id=request_id,
                            tokens_in=res.tokens_in,
                            tokens_out=res.tokens_out,
                            latency_ms=res.latency_ms,
                        )
                else:
                    logger.warning("Explainer number preservation failed; falling back to safe original")
            except Exception as exc:
                logger.debug("Explainer LLM fallback: %s", exc)

        if not final_text:
            det = _deterministic_explain(cleaned, language)
            final_text = det if numbers_preserved(cleaned, det) else cleaned

        app_cache.set(cache_key, final_text, ttl_seconds=3600.0)
        return ExplainResponse(
            original_text=cleaned,
            explained_text=final_text,
            language=language,
            level="new",
            preserved_numbers=preserved,
            cached=False,
        )

    def explain_batch(
        self,
        *,
        texts: List[str],
        language: SupportedLanguage = "en",
        user_id: Optional[str] = None,
        request_id: Optional[str] = None,
    ) -> ExplainBatchResponse:
        """Translate a batch of UI/report/news strings into en/hi/ml with caching & number preservation."""
        if language == "en":
            return ExplainBatchResponse(language=language, translations=list(texts), cached_count=len(texts))

        results: List[Optional[str]] = [None] * len(texts)
        missing_indices: List[int] = []
        cached_count = 0

        for idx, raw in enumerate(texts):
            cleaned = (raw or "").strip()
            if not cleaned:
                results[idx] = raw
                continue
            c_key = f"tr_batch:{language}:{hash(cleaned)}"
            hit = app_cache.get(c_key)
            if isinstance(hit, str):
                results[idx] = hit
                cached_count += 1
            else:
                missing_indices.append(idx)

        if missing_indices:
            # Join missing items with a clear line separator so one web translate call handles the batch
            for chunk_start in range(0, len(missing_indices), 10):
                chunk_idxs = missing_indices[chunk_start : chunk_start + 10]
                joined = "\n".join((texts[i] or "").replace("\n", " ").strip() for i in chunk_idxs)
                web_out = _translate_via_web(joined, language)
                split_lines = web_out.splitlines() if web_out else []
                for pos, orig_idx in enumerate(chunk_idxs):
                    orig_txt = (texts[orig_idx] or "").strip()
                    cand = split_lines[pos].strip() if pos < len(split_lines) else ""
                    if cand and numbers_preserved(orig_txt, cand):
                        final = cand
                    else:
                        final = self.explain(
                            text=orig_txt,
                            language=language,
                            user_id=user_id,
                            request_id=request_id,
                        ).explained_text
                    results[orig_idx] = final
                    app_cache.set(f"tr_batch:{language}:{hash(orig_txt)}", final, ttl_seconds=3600.0)

        return ExplainBatchResponse(
            language=language,
            translations=[r if r is not None else t for r, t in zip(results, texts)],
            cached_count=cached_count,
        )

    def get_glossary(
        self,
        term: str,
        lang: SupportedLanguage = "en",
    ) -> GlossaryEntry:
        clean_term = (term or "").strip()
        norm_key = clean_term.lower()
        cache_key = f"glossary:{norm_key}:{lang}"

        mem = app_cache.get(cache_key)
        if isinstance(mem, str):
            return GlossaryEntry(term=clean_term, lang=lang, definition=mem)

        client = get_supabase_client()
        if client is not None:
            try:
                res = (
                    client.table("glossary_cache")
                    .select("definition")
                    .eq("term", clean_term)
                    .eq("lang", lang)
                    .limit(1)
                    .execute()
                )
                if res.data and res.data[0].get("definition"):
                    defn = str(res.data[0]["definition"])
                    app_cache.set(cache_key, defn, ttl_seconds=86400.0)
                    return GlossaryEntry(term=clean_term, lang=lang, definition=defn)
            except Exception as exc:
                logger.debug("Supabase glossary_cache read skipped: %s", exc)

        definition = ""
        if norm_key in _BUILTIN_GLOSSARY:
            definition = _BUILTIN_GLOSSARY[norm_key].get(lang) or _BUILTIN_GLOSSARY[norm_key]["en"]

        if not definition and self._llm.is_configured:
            try:
                lang_name = {"en": "simple English", "hi": "Hindi", "ml": "Malayalam"}[lang]
                res = self._llm.generate_text(
                    system_prompt=(
                        f"Define the financial term clearly in 1-2 short sentences in {lang_name} "
                        "for a first-time investor. No investment advice."
                    ),
                    user_prompt=clean_term,
                    tier="fast",
                    temperature=0.0,
                    agent_name="explainer",
                )
                guarded = enforce_guardrails(str(res.data), agent_name="explainer")
                if guarded.passed:
                    definition = guarded.text
            except Exception:
                definition = ""

        if not definition:
            en_def = (
                f"{clean_term}: a standard market or risk metric used to evaluate financial performance and risk."
            )
            if lang in ("hi", "ml"):
                definition = _translate_via_web(en_def, lang) or en_def
            else:
                definition = en_def

        app_cache.set(cache_key, definition, ttl_seconds=86400.0)
        if client is not None:
            try:
                client.table("glossary_cache").upsert(
                    {"term": clean_term, "lang": lang, "definition": definition}
                ).execute()
            except Exception:
                pass

        return GlossaryEntry(term=clean_term, lang=lang, definition=definition)
