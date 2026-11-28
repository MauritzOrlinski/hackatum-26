"""Tests for NGeo Impact Finance. Deterministic seeds, no database, no network."""

import ast
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest

from waterpoint import funding
from waterpoint.funding import (
    CommunityConfig, CommunitySuggestion, FinancialProfile, ImpactConfig, ImpactInputs, LoanTerms, SimulationConfig,
    approve_decision, assess_impact, assess_repayment, beta_posterior, blend_proposal, pooled_beta_posteriors,
    recommend_financing, summarise_community,
)
from waterpoint.funding.engine import (
    FinancialReliabilityEngine, FinancingRecommendationEngine, ImpactAssessmentEngine,
)
from waterpoint.funding.repayment_assessment import unit_debt_service

FAST = SimulationConfig(n_sims=2_000)
STRONG = ImpactInputs(execution=0.9, measured_impact=0.9, durability=0.9, measured_verdict="evidence found")
WEAK = ImpactInputs(execution=0.2, measured_impact=0.2, durability=0.2, measured_verdict="evidence found")
RICH = FinancialProfile(annual_income=900_000, operating_costs=500_000, existing_debt_service=0.0,
                        available_cash=300_000, data_origin="observed")
POOR = FinancialProfile(annual_income=80_000, operating_costs=60_000, existing_debt_service=0.0,
                        available_cash=5_000, data_origin="observed")


def loan(amount=200_000):
    return LoanTerms(amount=amount, annual_rate=0.08, years=5)


# ---- Bayesian model ---------------------------------------------------------------------------


def test_beta_posterior_mean_interval_and_data_effect():
    small = beta_posterior(3, 1)
    large = beta_posterior(30, 10)
    assert abs(small["expected_success_probability"] - 4 / 6) < 1e-12
    lo, hi = small["credible_interval_95"]
    assert 0 < lo < small["expected_success_probability"] < hi < 1
    lo2, hi2 = large["credible_interval_95"]
    assert (hi2 - lo2) < (hi - lo)  # more evidence, narrower interval
    assert beta_posterior(3, 1) == beta_posterior(3, 1)  # seeded, reproducible


def test_beta_posterior_rejects_bad_input():
    with pytest.raises(ValueError):
        beta_posterior(-1, 2)
    with pytest.raises(ValueError):
        beta_posterior(1, 1, alpha=0)


def test_partial_pooling_shrinks_small_groups_more():
    groups = {"tiny": (2, 0), "big": (80, 20), "mid": (30, 30), "other": (50, 50)}
    out = pooled_beta_posteriors(groups)
    assert out["tiny"]["shrinkage_weight"] > out["big"]["shrinkage_weight"]
    assert out["tiny"]["expected_success_probability"] < 2 / 2 * 0.95  # pulled well below the raw 100 %
    assert abs(out["big"]["expected_success_probability"] - 0.8) < 0.05
    assert out["tiny"]["pooled_mean"] == out["big"]["pooled_mean"]


# ---- Criterion A ------------------------------------------------------------------------------


def test_full_evidence_matches_original_formula_and_capacity():
    res = assess_impact(STRONG, project_budget=100_000)
    assert abs(res.score - 0.9) < 1e-9
    legacy = ImpactAssessmentEngine.calculate_impact_score(0.8, 0.6, 0.7)
    assert abs(legacy - 0.675) < 1e-12
    full = assess_impact(ImpactInputs(0.8, 0.6, 0.7, measured_verdict="evidence found"), project_budget=100_000)
    assert abs(full.capacity.low - 67_500) < 1e-6 and abs(full.capacity.high - 67_500) < 1e-6  # no uncertainty, no spread


def test_missing_dimension_is_not_zero_and_widens_uncertainty():
    res = assess_impact(
        ImpactInputs(execution=0.8, measured_impact=0.6, durability=None, measured_verdict="evidence found"),
        project_budget=100_000,
    )
    assert res.status == "assessed" and res.missing_dimensions == ("durability",)
    assert abs(res.coverage - 0.75) < 1e-12
    assert abs(res.score - (0.25 * 0.8 + 0.5 * 0.6) / 0.75) < 1e-12  # rescaled, not treated as 0
    lo, hi = res.score_interval
    assert lo <= res.score <= hi and hi - lo > 0.1
    assert res.capacity.low < res.score * 100_000 < res.capacity.high


def test_inconclusive_is_unknown_not_failure():
    res = assess_impact(
        ImpactInputs(execution=0.8, measured_impact=0.9, durability=0.8, measured_verdict="inconclusive"),
        project_budget=100_000,
    )
    assert "measured_impact" in res.missing_dimensions
    assert res.status == "assessed" and res.verdict == "inconclusive"
    assert res.score > 0.5 and res.capacity.central > 0


def test_no_evidence_verdict_supports_no_impact_funding():
    res = assess_impact(
        ImpactInputs(execution=0.9, measured_impact=0.3, durability=0.9, measured_verdict="no_evidence"),
        project_budget=100_000,
    )
    assert res.verdict == "no evidence"
    assert (res.capacity.low, res.capacity.central, res.capacity.high) == (0.0, 0.0, 0.0)


def test_too_little_evidence_is_insufficient_not_zero():
    res = assess_impact(ImpactInputs(execution=0.9), project_budget=100_000)
    assert res.status == "insufficient_evidence"
    assert res.score is None and res.capacity is None  # None, not 0.0


def test_success_probability_needs_enough_comparable_projects():
    few = assess_impact(ImpactInputs(0.8, 0.8, 0.8, measured_verdict="evidence found", successes=1, failures=1),
                        project_budget=1000)
    many = assess_impact(ImpactInputs(0.8, 0.8, 0.8, measured_verdict="evidence found", successes=8, failures=2),
                         project_budget=1000)
    assert few.success_probability is None
    lo, hi = many.success_interval
    assert lo < many.success_probability < hi and many.n_comparable_projects == 10


def test_capacity_is_bounded_by_financing_need():
    res = assess_impact(STRONG, project_budget=500_000, financing_need=100_000)
    assert res.capacity.high <= 100_000 + 1e-6


def test_impact_weights_are_configurable_and_validated():
    cfg = ImpactConfig(weights={"execution": 0.5, "measured_impact": 0.3, "durability": 0.2})
    res = assess_impact(ImpactInputs(1.0, 0.0, 0.5, measured_verdict="evidence found"), project_budget=1, config=cfg)
    assert abs(res.score - (0.5 + 0.0 + 0.1)) < 1e-12
    with pytest.raises(ValueError):
        ImpactConfig(weights={"execution": 0.5, "measured_impact": 0.5, "durability": 0.5})


# ---- Criterion B ------------------------------------------------------------------------------


def test_unit_schedule_repays_principal_with_grace_and_fees():
    r = 0.10
    plain = unit_debt_service(r, 3)
    assert abs(sum(p / (1 + r) ** (t + 1) for t, p in enumerate(plain)) - 1.0) < 1e-9
    grace = unit_debt_service(r, 3, grace_years=1)
    assert abs(grace[0] - r) < 1e-12  # interest only in the grace year
    assert abs(sum(p / (1 + r) ** (t + 1) for t, p in enumerate(grace)) - 1.0) < 1e-9
    fee = unit_debt_service(r, 3, upfront_fee_pct=0.02)
    assert abs(fee[0] - plain[0] - 0.02) < 1e-12 and np.allclose(fee[1:], plain[1:])


def test_dscr_reflects_requested_amount_not_a_constant():
    cf = 100_000
    max_loan = FinancialReliabilityEngine.assess_repayment_capacity(cf, 1.0, 0.08, 5)["max_affordable_loan"]
    at_max = FinancialReliabilityEngine.assess_repayment_capacity(cf, max_loan, 0.08, 5)["dscr"]
    half = FinancialReliabilityEngine.assess_repayment_capacity(cf, max_loan / 2, 0.08, 5)["dscr"]
    double = FinancialReliabilityEngine.assess_repayment_capacity(cf, max_loan * 2, 0.08, 5)["dscr"]
    assert abs(at_max - 1.25) < 0.01
    assert abs(half - 2.5) < 0.02
    assert double < 1.0  # an oversized request is visible in the DSCR


def test_legacy_repayment_statuses_distinguish_missing_from_negative():
    missing = FinancialReliabilityEngine.assess_repayment_capacity(None, 100_000, 0.08, 5)
    negative = FinancialReliabilityEngine.assess_repayment_capacity(-5_000, 100_000, 0.08, 5)
    assert missing["status"] == "insufficient_financial_data" and missing["max_affordable_loan"] is None
    assert negative["status"] == "no_cash_flow_capacity" and negative["max_affordable_loan"] == 0.0


def test_existing_debt_reduces_affordable_loan():
    free = assess_repayment(RICH, loan(), config=FAST)
    indebted = assess_repayment(
        FinancialProfile(annual_income=900_000, operating_costs=500_000, existing_debt_service=250_000,
                         available_cash=300_000, data_origin="observed"), loan(), config=FAST)
    assert indebted.max_affordable_loan_deterministic < free.max_affordable_loan_deterministic
    assert any("existing debt" in f.lower() for f in indebted.risk_factors)


def test_insufficient_financial_data_is_not_a_bad_borrower():
    res = assess_repayment(FinancialProfile(), loan(), config=FAST)
    assert res.status == "insufficient_financial_data"
    assert res.risk_category == "unassessed"  # not "high"
    assert res.loan_capacity is None and res.scenario_repayment_rate is None
    assert any("cash flow" in m for m in res.missing_information)
    # cash flow known but existing debt unknown is also insufficient
    partial = assess_repayment(FinancialProfile(cfads=100_000), loan(), config=FAST)
    assert partial.status == "insufficient_financial_data"
    assert any("existing debt service" in m for m in partial.missing_information)


def test_negative_cash_flow_is_a_real_finding():
    res = assess_repayment(FinancialProfile(cfads=-10_000, existing_debt_service=0.0), loan(), config=FAST)
    assert res.status == "no_cash_flow_capacity"
    assert res.loan_capacity.high == 0.0 and res.risk_category == "high"


def test_monte_carlo_is_deterministic_and_default_is_10000_runs():
    a = assess_repayment(RICH, loan(100_000))
    b = assess_repayment(RICH, loan(100_000))
    assert a.scenario_repayment_rate == b.scenario_repayment_rate
    assert a.loan_capacity == b.loan_capacity
    assert a.simulation["n_sims"] == 10_000


def test_extreme_scenarios():
    tiny = assess_repayment(RICH, loan(20_000), config=FAST)
    huge = assess_repayment(RICH, loan(20_000_000), config=FAST)
    assert tiny.scenario_repayment_rate >= 0.95 and tiny.risk_category == "low"
    assert huge.scenario_repayment_rate <= 0.05 and huge.risk_category == "high"
    assert tiny.scenario_repayment_rate >= assess_repayment(RICH, loan(600_000), config=FAST).scenario_repayment_rate
    low, high = tiny.scenario_rate_range
    assert 0.0 <= low <= high <= 1.0


def test_probability_of_repayment_needs_historical_calibration():
    plain = assess_repayment(RICH, loan(), config=FAST)
    assert plain.repayment_probability is None and "not a validated probability" in plain.probability_basis
    few = assess_repayment(RICH, loan(), config=FAST, calibration=(10, 9))
    enough = assess_repayment(RICH, loan(), config=FAST, calibration=(40, 36))
    assert few.repayment_probability is None
    assert enough.repayment_probability["n_loans"] == 40
    lo, hi = enough.repayment_probability["interval_95"]
    assert lo < enough.repayment_probability["estimate"] < hi


def test_simulated_data_is_labelled():
    sim = FinancialProfile(annual_income=500_000, operating_costs=300_000, existing_debt_service=0.0,
                           data_origin="simulated")
    res = assess_repayment(sim, loan(), config=FAST)
    assert res.data_origin == "simulated" and res.explanation[0].startswith("SIMULATED DATA")
    rec = recommend_financing(200_000, assess_impact(STRONG, project_budget=200_000), res)
    assert rec.data_origin == "simulated" and rec.explanation[0].startswith("SIMULATED DATA")


# ---- Phase 4: recommendation --------------------------------------------------------------------


def test_high_impact_poor_repayment_gets_no_oversized_loan():
    impact = assess_impact(STRONG, project_budget=200_000)
    repay = assess_repayment(POOR, loan(200_000), config=FAST)
    rec = recommend_financing(200_000, impact, repay)
    assert rec.status == "complete"
    assert rec.recommended_loan <= repay.loan_capacity.low + 1e-6
    assert rec.recommended_loan <= impact.capacity.low + 1e-6
    assert rec.instrument in ("blended_finance", "grant")
    assert rec.recommended_grant > 0
    assert rec.recommended_loan + rec.recommended_grant <= min(200_000, impact.capacity.low) + 1e-6
    assert {a["instrument"] for a in rec.alternatives} >= {"recoverable_grant", "loan_guarantee", "project_level_financing"}
    assert rec.approval_status == "pending_review"


def test_low_impact_high_repayment_is_not_funded_beyond_impact_evidence():
    impact = assess_impact(WEAK, project_budget=200_000)
    repay = assess_repayment(RICH, loan(200_000), config=FAST)
    rec = recommend_financing(200_000, impact, repay)
    assert rec.recommended_loan <= impact.capacity.low + 1e-6 < 200_000
    assert rec.recommended_grant == 0.0 and rec.instrument == "partial_loan"


def test_insufficient_financial_data_gives_pending_not_rejection():
    impact = assess_impact(STRONG, project_budget=200_000)
    repay = assess_repayment(FinancialProfile(), loan(200_000), config=FAST)
    rec = recommend_financing(200_000, impact, repay)
    assert rec.status == "provisional" and rec.instrument == "pending_financial_assessment"
    assert rec.recommended_loan is None and rec.recommended_grant is None  # None, not 0
    assert any("financial" in e.lower() for e in rec.explanation)
    assert any(a["instrument"] == "grant_or_recoverable_grant_review" for a in rec.alternatives)


def test_insufficient_impact_evidence_gives_pending_not_failure():
    impact = assess_impact(ImpactInputs(execution=0.9), project_budget=200_000)
    rec = recommend_financing(200_000, impact, assess_repayment(RICH, loan(200_000), config=FAST))
    assert rec.instrument == "pending_impact_assessment" and rec.recommended_loan is None


def test_inconclusive_impact_still_allows_a_loan():
    impact = assess_impact(
        ImpactInputs(execution=0.9, measured_impact=0.9, durability=0.9, measured_verdict="inconclusive"),
        project_budget=200_000)
    rec = recommend_financing(200_000, impact, assess_repayment(RICH, loan(200_000), config=FAST))
    assert impact.verdict == "inconclusive" and rec.recommended_loan > 0 and rec.instrument != "no_loan_supported"


def test_uncertainty_is_preserved_through_the_recommendation():
    impact = assess_impact(
        ImpactInputs(execution=0.8, measured_impact=0.7, durability=None, measured_verdict="evidence found"),
        project_budget=200_000)
    rec = recommend_financing(200_000, impact, assess_repayment(RICH, loan(200_000), config=FAST))
    r = rec.loan_range
    assert r.low <= r.central <= r.high and r.high > r.low
    assert rec.recommended_loan == r.low <= 200_000
    assert rec.impact_capacity == impact.capacity and rec.repayment_capacity is not None


def test_only_an_authorised_reviewer_can_approve():
    impact = assess_impact(STRONG, project_budget=200_000)
    rec = recommend_financing(200_000, impact, assess_repayment(POOR, loan(200_000), config=FAST))
    with pytest.raises(PermissionError):
        approve_decision(rec, reviewer_id="u1", reviewer_role="community_member",
                         approved_loan=rec.recommended_loan, rationale="looks fine")
    with pytest.raises(ValueError):
        approve_decision(rec, reviewer_id="r1", reviewer_role="lender_reviewer",
                         approved_loan=rec.loan_range.high * 2, rationale="more")
    ok = approve_decision(rec, reviewer_id="r1", reviewer_role="lender_reviewer",
                          approved_loan=rec.recommended_loan, approved_grant=rec.recommended_grant,
                          rationale="meets the evidence-based proposal")
    assert ok.override is False and ok.model_version == rec.model_version
    forced = approve_decision(rec, reviewer_id="r1", reviewer_role="funding_committee",
                              approved_loan=rec.loan_range.high * 2, rationale="committee decision",
                              override_reason="co-financing confirmed")
    assert forced.override is True and forced.override_reason == "co-financing confirmed"


def test_legacy_recommendation_no_longer_gives_full_grant_for_low_impact():
    low = FinancingRecommendationEngine.generate_recommendation(100_000, 0.2, 500_000, 120_000)
    assert low["recommended_grant"] == 0.0 and low["recommended_loan"] <= 20_000 + 1e-6
    high = FinancingRecommendationEngine.generate_recommendation(100_000, 0.8, 40_000, 120_000)
    assert high["financing_instrument"] == "Blended Finance (Loan + Grant)"
    assert high["recommended_loan"] == 40_000 and high["recommended_grant"] <= 80_000 - 40_000 + 1e-6


def test_legacy_bayesian_update_keeps_original_keys():
    out = ImpactAssessmentEngine.update_bayesian_success_probability(1, 1, 7, 3)
    assert {"alpha", "beta", "expected_success_probability"} <= set(out)
    assert out["alpha"] == 8 and out["beta"] == 4 and "credible_interval_95" in out


# ---- Phase 5: community ------------------------------------------------------------------------

T0 = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)


def sug(pid, amount, minutes=0, project="p1"):
    return CommunitySuggestion(project, pid, amount, T0 + timedelta(minutes=minutes))


def spread(amounts):
    return [sug(f"u{i}", a, minutes=120 * i) for i, a in enumerate(amounts)]


def test_median_resists_extreme_suggestions():
    amounts = [90_000, 90_000, 100_000, 100_000, 110_000, 120_000, 300_000]
    summary = summarise_community(spread(amounts), requested_amount=100_000)
    assert summary.median == 100_000 and summary.median < float(np.mean(amounts))
    assert summary.usable and summary.n_participants == 7


def test_invalid_and_repeated_suggestions_are_handled():
    items = spread([90_000, 95_000, 100_000, 105_000, 110_000]) + [
        sug("bad1", -5), sug("bad2", float("nan")), sug("bad3", 1_000_000),
        sug("repeat", 50_000, 1), sug("repeat", 80_000, 2),
        *[sug("spammer", 10_000 + i, 3 + i) for i in range(4)],
    ]
    s = summarise_community(items, requested_amount=100_000)
    assert s.rejected["amount_not_positive"] == 1 and s.rejected["amount_not_a_number"] == 1
    assert s.rejected["amount_above_allowed_range"] == 1 and s.rejected["too_many_submissions"] == 4
    assert s.n_participants == 6  # five regular + "repeat" counted once, spammer excluded
    assert s.n_submissions == len(items)


def test_burst_of_submissions_is_flagged_and_ignored():
    burst = [sug(f"b{i}", 100_000 + i, minutes=0) for i in range(12)]
    s = summarise_community(burst, requested_amount=100_000)
    assert "burst_of_submissions" in s.flags and not s.usable
    out = blend_proposal(70_000, s, ceiling=90_000)
    assert out["proposal"] == 70_000 and out["community_used"] is False and out["weights_applied"] == (1.0, 0.0)


def test_identical_amounts_are_flagged():
    same = [sug(f"i{i}", 100_000, minutes=100 * i) for i in range(12)]
    assert "identical_amounts" in summarise_community(same, requested_amount=100_000).flags


def test_too_few_participants_is_not_used():
    s = summarise_community(spread([100_000, 120_000]), requested_amount=100_000)
    assert not s.usable and "at least" in s.message


def test_blend_uses_configured_weights_and_never_exceeds_the_ceiling():
    s = summarise_community(spread([90_000] * 3 + [91_000, 89_000, 92_000]), requested_amount=100_000)
    assert s.usable is False or s.median is not None  # identical-amount rule needs 10+ participants
    s = summarise_community(spread([88_000, 90_000, 92_000, 90_000, 91_000, 89_000]), requested_amount=100_000)
    assert s.usable and s.median == 90_000
    free = blend_proposal(70_000, s, ceiling=100_000)
    assert abs(free["proposal"] - (0.7 * 70_000 + 0.3 * 90_000)) < 1e-9 and free["capped"] is False
    capped = blend_proposal(70_000, s, ceiling=72_000)
    assert capped["proposal"] == 72_000 and capped["capped"] is True and capped["uncapped_proposal"] > 72_000
    assert capped["advisory_only"] is True
    with pytest.raises(ValueError):
        blend_proposal(70_000, s, ceiling=None, cfg=CommunityConfig(model_weight=0.5, community_weight=0.6))


def test_community_cannot_approve_funds():
    assert not [n for n in dir(funding.community) if "approve" in n.lower()] if hasattr(funding, "community") else True
    import waterpoint.funding.community as community
    assert not [n for n in dir(community) if "approve" in n.lower()]
    assert funding.hash_participant("user-1", "salt") != funding.hash_participant("user-1", "other")
    assert "user-1" not in funding.hash_participant("user-1", "salt")


# ---- Code hygiene ---------------------------------------------------------------------------------


def test_every_function_and_class_has_a_one_sentence_docstring():
    root = Path(funding.__file__).parent
    for path in root.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                doc = ast.get_docstring(node)
                assert doc, f"{path.name}:{node.name} has no docstring"
                assert doc.strip().splitlines()[0].strip().endswith("."), f"{path.name}:{node.name}"
