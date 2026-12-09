from app.citations.verifier import ClaimItem, EvidenceItem, verify_claims


def test_fact_claim_verified_with_normalized_whitespace_and_matching_number():
    ev = EvidenceItem(
        id="ev-1",
        source_type="filing",
        title="Q2 Filing",
        url="https://www.nseindia.com/",
        retrieved_at="2026-12-09T10:00:00Z",
        passage="Consolidated revenue increased by 7.2% year-on-year to Rs 2,40,000 crore.",
        source_text=(
            "Press release.\n\n  consolidated   revenue   increased by 7.2%   year-on-year "
            "to Rs 2,40,000 crore in the reported quarter.\nEnd."
        ),
    )
    clm = ClaimItem(
        id="c-1",
        type="fact",
        text="Consolidated revenue grew 7.2% YoY to Rs 2,40,000 crore.",
        evidence_ids=["ev-1"],
    )
    res = verify_claims([clm], [ev])
    assert res.verified_claims == 1
    assert res.claims[0].status == "verified"
    assert res.citation_score == 100.0


def test_fact_claim_unverified_on_passage_mismatch_or_number_drift():
    ev_missing_passage = EvidenceItem(
        id="ev-bad",
        source_type="news",
        passage="Profit jumped 45% in Q2.",
        source_text="Revenue rose 6.0% in Q2 with stable margins.",
    )
    ev_number_drift = EvidenceItem(
        id="ev-good",
        source_type="news",
        passage="Revenue rose 6.0% in Q2 with stable margins.",
        source_text="Full report: Revenue rose 6.0% in Q2 with stable margins.",
    )
    c_missing = ClaimItem(
        id="c-miss",
        type="fact",
        text="Profit jumped 45% in Q2.",
        evidence_ids=["ev-bad"],
    )
    c_drift = ClaimItem(
        id="c-drift",
        type="fact",
        text="Revenue rose 14.5% in Q2.",
        evidence_ids=["ev-good"],
    )

    res = verify_claims([c_missing, c_drift], [ev_missing_passage, ev_number_drift])
    assert res.verified_claims == 0
    assert res.claims[0].status == "unverified"
    assert res.claims[1].status == "unverified"
    assert res.citation_score == 0.0


def test_computed_claim_recomputation_and_tolerance():
    ev = EvidenceItem(
        id="ev-bal",
        source_type="statement",
        passage="Net debt stood at Rs 820 cr and TTM EBITDA was Rs 1,000 cr.",
        source_text="Balance sheet summary: Net debt stood at Rs 820 cr and TTM EBITDA was Rs 1,000 cr.",
    )
    c_ok = ClaimItem(
        id="c-comp-ok",
        type="computed",
        text="Net debt-to-EBITDA is 0.82x.",
        evidence_ids=["ev-bal"],
        formula="net_debt / ttm_ebitda",
        inputs={"net_debt": 820, "ttm_ebitda": 1000},
    )
    c_bad = ClaimItem(
        id="c-comp-bad",
        type="computed",
        text="Net debt-to-EBITDA is 0.45x.",
        evidence_ids=["ev-bal"],
        formula="net_debt / ttm_ebitda",
        inputs={"net_debt": 820, "ttm_ebitda": 1000},
    )
    c_unsafe = ClaimItem(
        id="c-comp-unsafe",
        type="computed",
        text="Result is 0.82.",
        evidence_ids=["ev-bal"],
        formula="__import__('os').system('echo pwned')",
        inputs={"net_debt": 820},
    )

    res = verify_claims([c_ok, c_bad, c_unsafe], [ev])
    assert res.claims[0].status == "verified"
    assert res.claims[1].status == "unverified"
    assert res.claims[2].status == "unverified"


def test_inference_requires_verified_supporting_claim():
    ev = EvidenceItem(
        id="ev-1",
        source_type="news",
        passage="Deposit growth reached 15.0% YoY.",
        source_text="Bank results: Deposit growth reached 15.0% YoY.",
    )
    c_fact = ClaimItem(
        id="c-1",
        type="fact",
        text="Deposits grew 15.0% YoY.",
        evidence_ids=["ev-1"],
    )
    c_unverified_fact = ClaimItem(
        id="c-2",
        type="fact",
        text="Loan book grew 99% YoY.",
        evidence_ids=["ev-missing"],
    )
    c_inf_ok = ClaimItem(
        id="c-3",
        type="inference",
        text="Higher deposit growth improves funding stability (AI inference).",
        supports=["c-1"],
    )
    c_inf_bad = ClaimItem(
        id="c-4",
        type="inference",
        text="Unsupported leap (AI inference).",
        supports=["c-2"],
    )
    c_inf_cycle = ClaimItem(
        id="c-5",
        type="inference",
        text="Self-referencing inference (AI inference).",
        supports=["c-5"],
    )

    res = verify_claims([c_fact, c_unverified_fact, c_inf_ok, c_inf_bad, c_inf_cycle], [ev])
    statuses = {c.id: c.status for c in res.claims}
    assert statuses["c-1"] == "verified"
    assert statuses["c-2"] == "unverified"
    assert statuses["c-3"] == "verified"
    assert statuses["c-4"] == "unverified"
    assert statuses["c-5"] == "unverified"
