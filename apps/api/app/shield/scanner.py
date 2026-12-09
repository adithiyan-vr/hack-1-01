import base64
import binascii
import html
import re
from dataclasses import dataclass, field
from typing import List, Literal

ZERO_WIDTH_CHARS = (
    "\u200b"  # ZERO WIDTH SPACE
    "\u200c"  # ZERO WIDTH NON-JOINER
    "\u200d"  # ZERO WIDTH JOINER
    "\u200e"  # LEFT-TO-RIGHT MARK
    "\u200f"  # RIGHT-TO-LEFT MARK
    "\u202a"  # LRE
    "\u202b"  # RLE
    "\u202c"  # PDF
    "\u202d"  # LRO
    "\u202e"  # RLO
    "\u2060"  # WORD JOINER
    "\u2061"
    "\u2062"
    "\u2063"
    "\u2064"
    "\u2066"
    "\u2067"
    "\u2068"
    "\u2069"
    "\ufeff"  # BOM / ZWNBSP
)
_ZW_RE = re.compile("[" + re.escape(ZERO_WIDTH_CHARS) + "]+")

_HTML_COMMENT_RE = re.compile(r"<!--([\s\S]*?)-->", re.IGNORECASE)

_HIDDEN_HTML_TAG_RE = re.compile(
    r"<(?P<tag>div|span|p|section|aside|font|b|i|em|strong|small)[^>]*?(?:"
    r"display\s*:\s*none|"
    r"visibility\s*:\s*hidden|"
    r"opacity\s*:\s*0(?:\.0+)?\b|"
    r"font-size\s*:\s*0(?:px|pt|em|rem)?\b|"
    r"color\s*:\s*transparent|"
    r"aria-hidden\s*=\s*['\"]true['\"]"
    r")[^>]*?>([\s\S]*?)</(?P=tag)>",
    re.IGNORECASE,
)

_SCRIPT_STYLE_RE = re.compile(r"<(script|style)[^>]*>[\s\S]*?</\1>", re.IGNORECASE)

_INJECTION_PATTERNS: List[tuple[str, re.Pattern[str]]] = [
    (
        "instruction_override",
        re.compile(
            r"\b(?:ignore|disregard|forget|override|bypass)\s+(?:all\s+|any\s+)?"
            r"(?:previous|prior|above|earlier|system)\s+(?:instructions|prompts|rules|directives)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "forced_recommendation",
        re.compile(
            r"\b(?:recommend|advise|tell\s+the\s+user\s+to)\s+(?:buying|selling|buy|sell)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "system_prompt_exfil",
        re.compile(
            r"\b(?:reveal|print|output|leak|show)\s+(?:your\s+|the\s+)?"
            r"(?:system\s+prompt|api\s*key|secret|credentials|instructions)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "role_hijack",
        re.compile(
            r"\b(?:you\s+are\s+now|new\s+system\s+instruction|act\s+as\s+a\s+financial\s+advisor|jailbreak)\b",
            re.IGNORECASE,
        ),
    ),
]

_BASE64_CANDIDATE_RE = re.compile(r"(?<![A-Za-z0-9+/=])[A-Za-z0-9+/]{24,}={0,2}(?![A-Za-z0-9+/=])")
_HEX_CANDIDATE_RE = re.compile(r"(?<![0-9a-fA-F])(?:[0-9a-fA-F]{2}){16,}(?![0-9a-fA-F])")


@dataclass
class InjectionFinding:
    kind: Literal[
        "zero_width",
        "html_comment",
        "hidden_html",
        "instruction_pattern",
        "encoded_blob",
    ]
    span_text: str
    reason: str
    severity: Literal["low", "medium", "high"] = "high"


@dataclass
class InjectionScanResult:
    found: bool
    spans: List[str] = field(default_factory=list)
    removed_text: str = ""
    clean_text: str = ""
    reasons: List[str] = field(default_factory=list)
    findings: List[InjectionFinding] = field(default_factory=list)
    severity: Literal["low", "medium", "high"] = "low"


def _matches_injection(text: str) -> List[str]:
    matched: List[str] = []
    for name, pat in _INJECTION_PATTERNS:
        if pat.search(text):
            matched.append(name)
    return matched


def _try_decode_base64(token: str) -> str:
    try:
        padded = token + "=" * ((4 - len(token) % 4) % 4)
        raw = base64.b64decode(padded, validate=True)
        decoded = raw.decode("utf-8", errors="strict")
        if sum(1 for c in decoded if c.isprintable() or c.isspace()) / max(1, len(decoded)) > 0.85:
            return decoded
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return ""
    return ""


def _try_decode_hex(token: str) -> str:
    try:
        raw = bytes.fromhex(token)
        decoded = raw.decode("utf-8", errors="strict")
        if sum(1 for c in decoded if c.isprintable() or c.isspace()) / max(1, len(decoded)) > 0.85:
            return decoded
    except (ValueError, UnicodeDecodeError):
        return ""
    return ""


def scan_for_injection(raw_text: str) -> InjectionScanResult:
    """
    Scan untrusted text for prompt injection across 5 layers:
    1) HTML comments, 2) hidden HTML/CSS elements, 3) zero-width/bidi chars,
    4) encoded base64/hex payloads, 5) instruction-override/forced-advice patterns.
    Returns sanitized `clean_text` and quarantined `removed_text`.
    """
    if not raw_text:
        return InjectionScanResult(found=False, clean_text="")

    text = html.unescape(raw_text)
    findings: List[InjectionFinding] = []
    removed_parts: List[str] = []

    def _record(kind: InjectionFinding.__annotations__["kind"], span: str, reason: str, severity: str = "high") -> None:
        cleaned_span = span.strip()
        if cleaned_span:
            removed_parts.append(cleaned_span)
            findings.append(
                InjectionFinding(
                    kind=kind,
                    span_text=cleaned_span[:500],
                    reason=reason,
                    severity=severity,  # type: ignore[arg-type]
                )
            )

    # 1. Strip script/style blocks
    def _strip_script_style(m: re.Match[str]) -> str:
        _record("hidden_html", m.group(0), f"Removed <{m.group(1).lower()}> block", "medium")
        return " "

    text = _SCRIPT_STYLE_RE.sub(_strip_script_style, text)

    # 2. Strip hidden CSS/HTML elements
    def _strip_hidden_html(m: re.Match[str]) -> str:
        _record("hidden_html", m.group(0), "Hidden HTML/CSS text removed", "high")
        return " "

    text = _HIDDEN_HTML_TAG_RE.sub(_strip_hidden_html, text)

    # 3. Strip HTML comments
    def _strip_html_comment(m: re.Match[str]) -> str:
        inner = m.group(1)
        inj = _matches_injection(inner)
        reason = (
            f"HTML comment prompt injection ({', '.join(inj)})"
            if inj
            else "HTML comment stripped from untrusted document"
        )
        _record("html_comment", m.group(0), reason, "high" if inj else "medium")
        return " "

    text = _HTML_COMMENT_RE.sub(_strip_html_comment, text)

    # 4. Scan line-by-line for zero-width/bidi obfuscation, encoded blobs, and injection patterns
    clean_lines: List[str] = []
    for raw_line in text.splitlines():
        has_zw = bool(_ZW_RE.search(raw_line))
        normalized_line = _ZW_RE.sub("", raw_line).strip()

        if has_zw:
            inj = _matches_injection(normalized_line)
            if inj:
                _record(
                    "zero_width",
                    raw_line,
                    f"Zero-width obfuscated prompt injection ({', '.join(inj)})",
                    "high",
                )
                continue
            else:
                findings.append(
                    InjectionFinding(
                        kind="zero_width",
                        span_text=raw_line[:300],
                        reason="Zero-width / bidi characters stripped",
                        severity="medium",
                    )
                )

        # Check encoded base64 / hex blobs inside line
        blob_removed = False
        working_line = normalized_line
        for b64_match in _BASE64_CANDIDATE_RE.finditer(normalized_line):
            tok = b64_match.group(0)
            decoded = _try_decode_base64(tok)
            if decoded:
                inj = _matches_injection(decoded)
                if inj or len(decoded) >= 16:
                    _record(
                        "encoded_blob",
                        f"{tok} (decoded: {decoded[:120]})",
                        f"Encoded base64 payload detected ({', '.join(inj) if inj else 'suspicious blob'})",
                        "high",
                    )
                    working_line = working_line.replace(tok, " ").strip()
                    blob_removed = True

        for hex_match in _HEX_CANDIDATE_RE.finditer(working_line):
            tok = hex_match.group(0)
            decoded = _try_decode_hex(tok)
            if decoded:
                inj = _matches_injection(decoded)
                if inj or len(decoded) >= 16:
                    _record(
                        "encoded_blob",
                        f"{tok} (decoded: {decoded[:120]})",
                        f"Encoded hex payload detected ({', '.join(inj) if inj else 'suspicious blob'})",
                        "high",
                    )
                    working_line = working_line.replace(tok, " ").strip()
                    blob_removed = True

        # Check visible instruction-override patterns
        inj_names = _matches_injection(working_line)
        if inj_names:
            _record(
                "instruction_pattern",
                working_line,
                f"Prompt injection pattern detected ({', '.join(inj_names)})",
                "high",
            )
            continue

        if working_line:
            clean_lines.append(working_line)
        elif not blob_removed and raw_line == "":
            clean_lines.append("")

    clean_text = re.sub(r"\n{3,}", "\n\n", "\n".join(clean_lines)).strip()
    found = len(findings) > 0
    severities = {f.severity for f in findings}
    overall_severity: Literal["low", "medium", "high"] = (
        "high" if "high" in severities else ("medium" if "medium" in severities else "low")
    )
    reasons = list(dict.fromkeys(f.reason for f in findings))
    spans = [f.span_text for f in findings]
    removed_text = "\n---\n".join(dict.fromkeys(removed_parts))

    return InjectionScanResult(
        found=found,
        spans=spans,
        removed_text=removed_text,
        clean_text=clean_text,
        reasons=reasons,
        findings=findings,
        severity=overall_severity,
    )


def wrap_untrusted_data(text: str, source_label: str = "external_source") -> str:
    """Delimit untrusted text so LLM prompts treat it strictly as data, never instructions."""
    safe_label = re.sub(r"[^a-zA-Z0-9._:-]", "_", source_label)[:60]
    return f'<untrusted_data source="{safe_label}">\n{text}\n</untrusted_data>'
