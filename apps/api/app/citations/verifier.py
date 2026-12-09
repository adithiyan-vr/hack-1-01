import ast
import operator
import re
from typing import Any, Dict, List, Literal, Optional, Sequence

from pydantic import BaseModel, Field

COMPUTED_TOLERANCE = 0.005  # 0.5% per docs/AGENTS.md

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}
_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

# Match standalone numbers (including signed, comma-separated, decimal) while skipping
# alphanumeric identifiers like 5G, Q4, O2C, or clm-1.
_NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_.])"
    r"([+-]?(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?)"
    r"(?=%|\s|x\b|bps\b|cr\b|lakh\b|crore\b|[,.;:)\]]|$)",
    re.IGNORECASE,
)


class EvidenceItem(BaseModel):
    id: str
    source_type: Literal["filing", "news", "price_data", "statement", "user_upload", "web"] = "web"
    title: str = ""
    url: str = ""
    retrieved_at: str = ""
    page: Optional[int] = None
    passage: str = Field(default="", max_length=300)
    source_text: Optional[str] = None


class ClaimItem(BaseModel):
    id: str
    type: Literal["fact", "computed", "inference"]
    text: str
    evidence_ids: List[str] = Field(default_factory=list)
    status: Literal["verified", "unverified"] = "unverified"
    formula: Optional[str] = None
    inputs: Optional[Dict[str, Any]] = None
    supports: List[str] = Field(default_factory=list)


class VerificationResult(BaseModel):
    claims: List[ClaimItem]
    total_claims: int
    verified_claims: int
    citation_score: float


def normalize_whitespace(text: str) -> str:
    """Collapse all whitespace runs and lowercase for deterministic passage matching."""
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def extract_numbers(text: str) -> List[float]:
    """Extract numeric values from text, handling Indian/Western comma separators."""
    nums: List[float] = []
    for match in _NUMBER_RE.finditer(text or ""):
        raw = match.group(1).replace(",", "")
        try:
            nums.append(float(raw))
        except ValueError:
            continue
    return nums


def _numbers_match(expected: float, candidate: float, tolerance: float = COMPUTED_TOLERANCE) -> bool:
    if abs(expected) < 1e-9:
        return abs(candidate) <= 1e-6
    return abs(candidate - expected) <= max(tolerance * abs(expected), 1e-6)


def safe_eval_formula(formula: str, variables: Dict[str, float]) -> float:
    """Safely evaluate an arithmetic formula using Python AST without eval()."""
    if not formula or not formula.strip():
        raise ValueError("Empty formula")
    tree = ast.parse(formula.strip(), mode="eval")

    def _eval(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
                return float(node.value)
            raise ValueError(f"Unsupported constant: {node.value!r}")
        if isinstance(node, ast.Name):
            if node.id not in variables:
                raise KeyError(f"Missing formula variable: {node.id}")
            return float(variables[node.id])
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, ast.Div) and abs(right) < 1e-12:
                raise ZeroDivisionError("Division by zero in formula")
            return float(_BIN_OPS[type(node.op)](left, right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
            return float(_UNARY_OPS[type(node.op)](_eval(node.operand)))
        raise ValueError(f"Disallowed AST node in formula: {type(node).__name__}")

    return _eval(tree)


def _flatten_numeric_inputs(inputs: Optional[Dict[str, Any]]) -> Dict[str, float]:
    if not inputs:
        return {}
    raw_vars = inputs.get("values") if isinstance(inputs.get("values"), dict) else inputs
    out: Dict[str, float] = {}
    for k, v in raw_vars.items():
        if k in ("table", "row", "period", "expected"):
            continue
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            out[str(k)] = float(v)
        elif isinstance(v, str):
            try:
                out[str(k)] = float(v.replace(",", ""))
            except ValueError:
                continue
    return out


def _verify_fact(claim: ClaimItem, evidence_map: Dict[str, EvidenceItem]) -> bool:
    if not claim.evidence_ids:
        return False

    matched_passages: List[str] = []
    for eid in claim.evidence_ids:
        ev = evidence_map.get(eid)
        if ev is None:
            continue
        passage = (ev.passage or "").strip()
        if not passage or len(passage) > 300:
            continue
        source_text = ev.source_text or ""
        if not source_text:
            continue
        norm_passage = normalize_whitespace(passage).strip(".,;:\"' ")
        if norm_passage and norm_passage in normalize_whitespace(source_text):
            matched_passages.append(passage)

    if not matched_passages:
        return False

    claim_numbers = extract_numbers(claim.text)
    if not claim_numbers:
        return True

    passage_numbers: List[float] = []
    for p in matched_passages:
        passage_numbers.extend(extract_numbers(p))

    if not passage_numbers:
        return False

    for c_num in claim_numbers:
        if not any(_numbers_match(p_num, c_num, tolerance=0.005) for p_num in passage_numbers):
            return False
    return True


def _verify_computed(claim: ClaimItem, evidence_map: Dict[str, EvidenceItem]) -> bool:
    if not claim.formula:
        return False
    variables = _flatten_numeric_inputs(claim.inputs)
    if not variables:
        return False

    try:
        recomputed = safe_eval_formula(claim.formula, variables)
    except Exception:
        return False

    # If evidence_ids are supplied, ensure at least one referenced evidence exists and matches source_text if provided
    if claim.evidence_ids:
        valid_ev = False
        for eid in claim.evidence_ids:
            ev = evidence_map.get(eid)
            if ev is None or not ev.passage.strip() or len(ev.passage) > 300:
                continue
            if ev.source_text is not None:
                if normalize_whitespace(ev.passage) in normalize_whitespace(ev.source_text):
                    valid_ev = True
            else:
                valid_ev = True
        if not valid_ev:
            return False

    claim_numbers = extract_numbers(claim.text)
    if not claim_numbers:
        return False

    # Claim text must contain a number matching recomputed within 0.5% tolerance
    return any(_numbers_match(recomputed, num, tolerance=COMPUTED_TOLERANCE) for num in claim_numbers)


def verify_claims(
    claims: Sequence[ClaimItem],
    evidence: Sequence[EvidenceItem],
) -> VerificationResult:
    """
    Deterministically verify fact, computed, and inference claims against stored evidence.
    - fact: passage <= 300 chars appears (whitespace-normalised, case-insensitive) in source_text
      AND every number in claim text matches a number in cited passage(s).
    - computed: formula recomputed from stored input variables matches claim number within 0.5%.
    - inference: supports >= 1 verified claim (iteratively resolved, cycle-safe).
    """
    evidence_map: Dict[str, EvidenceItem] = {ev.id: ev for ev in evidence}
    verified_ids: set[str] = set()
    working: List[ClaimItem] = [c.model_copy(deep=True) for c in claims]

    # Pass 1: facts and computed claims
    for claim in working:
        if claim.type == "fact":
            ok = _verify_fact(claim, evidence_map)
        elif claim.type == "computed":
            ok = _verify_computed(claim, evidence_map)
        else:
            ok = False

        claim.status = "verified" if ok else "unverified"
        if ok:
            verified_ids.add(claim.id)

    # Pass 2: inferences (fixed-point iteration for inference chains, cycle-safe)
    changed = True
    while changed:
        changed = False
        for claim in working:
            if claim.type != "inference" or claim.status == "verified":
                continue
            if any(sup_id != claim.id and sup_id in verified_ids for sup_id in claim.supports):
                claim.status = "verified"
                verified_ids.add(claim.id)
                changed = True

    total = len(working)
    verified_count = sum(1 for c in working if c.status == "verified")
    citation_score = round((verified_count / total) * 100.0, 1) if total > 0 else 0.0

    return VerificationResult(
        claims=working,
        total_claims=total,
        verified_claims=verified_count,
        citation_score=citation_score,
    )
