"""Phase 4: combine the two independent assessments into a financing recommendation.

Charity-facing summary: only here are project impact and repayment capacity
brought together. The recommended loan never exceeds what either assessment
supports, and a project with strong impact but weak repayment capacity is not
rejected: grants, recoverable grants, guarantees or project-level financing
are offered as alternatives for a human reviewer to consider.

The output is a proposal. Only an authorised reviewer can approve funding.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from waterpoint.funding.schemas import (
    CapacityRange, FinancingRecommendation, FundingDecision, ImpactAssessment, RepaymentAssessment,
)
from waterpoint.funding.validation import finite

MODEL_VERSION = "recommendation-0.2"


@dataclass(frozen=True)
class RecommendationConfig:
    """Thresholds of the recommendation step. They are design choices that need empirical calibration."""

    strong_impact: float = 0.60  # conservative score from which grant-type support may be considered
    moderate_impact: float = 0.40
    tolerance: float = 0.01  # share of the request treated as "fully covered"
    authorised_roles: tuple[str, ...] = ("lender_reviewer", "funding_committee")


def _origin(*origins: str) -> str:
    """Combines the real-or-simulated labels of the inputs; simulated anywhere means simulated overall."""
    if "simulated" in origins:
        return "simulated"
    return "observed" if all(o == "observed" for o in origins) else "unverified"


def decide_financing(
    requested_amount: float,
    impact_capacity: CapacityRange | None,
    repayment_capacity: CapacityRange | None,
    *,
    impact_score_low: float | None,
    verdict: str | None,
    config: RecommendationConfig | None = None,
) -> dict:
    """Chooses the loan and any grant-type support from the two capacities, and explains why.

    L_recommended = min(requested, impact capacity, repayment capacity) using
    the conservative end of each range. A grant-type amount is offered only
    when repayment capacity is the limit, impact evidence is strong and the
    amount stays within what the impact evidence supports. A criterion that
    could not be assessed gives no loan figure ("pending"), not a rejection.
    """
    cfg = config or RecommendationConfig()
    R = finite("requested_amount", requested_amount, minimum=1e-9)

    if impact_capacity is None and repayment_capacity is None:
        return dict(status="insufficient_information", instrument="pending_information", loan=None, grant=None,
                    loan_range=None, binding=None,
                    alternatives=[{"instrument": "request_missing_documents",
                                   "reason": "Neither impact evidence nor financial documents are sufficient yet."}],
                    explanation=["Not enough information on either criterion. This is not a rejection."])
    if repayment_capacity is None:
        alts = []
        if impact_capacity and impact_capacity.low > 0 and (impact_score_low or 0) >= cfg.moderate_impact:
            alts.append({"instrument": "grant_or_recoverable_grant_review",
                         "reason": f"Impact evidence supports up to {min(R, impact_capacity.low):,.0f}; "
                                   "a reviewer can consider grant-type support without repayment data."})
        alts.append({"instrument": "request_financial_documents", "reason": "Needed before any loan can be sized."})
        return dict(status="provisional", instrument="pending_financial_assessment", loan=None, grant=None,
                    loan_range=None, binding=None, alternatives=alts,
                    explanation=["Financial data is insufficient, so no loan amount is proposed. "
                                 "This does not mean the NGO is unreliable."])
    if impact_capacity is None:
        return dict(status="provisional", instrument="pending_impact_assessment", loan=None, grant=None,
                    loan_range=None, binding=None,
                    alternatives=[{"instrument": "collect_impact_evidence",
                                   "reason": "Impact evidence is insufficient; this is a gap, not a poor result."}],
                    explanation=["Impact evidence is insufficient, so no loan amount is proposed."])

    i, r = impact_capacity, repayment_capacity
    loan_range = CapacityRange(
        min(R, i.low, r.low),
        max(min(R, i.low, r.low), min(R, i.central, r.central)),
        max(min(R, i.central, r.central), min(R, i.high, r.high)),
    )
    loan = loan_range.low
    candidates = {"requested amount": R, "impact evidence": i.low, "repayment capacity": r.low}
    binding = min(candidates, key=candidates.get)
    impact_supported = min(R, i.low)
    explanation = [f"Requested {R:,.0f}; impact evidence supports {i.low:,.0f}; repayment capacity {r.low:,.0f} "
                   f"(conservative values). Recommended loan {loan:,.0f}, limited by {binding}."]
    grant, alternatives = 0.0, []
    strong = (impact_score_low or 0) >= cfg.strong_impact and verdict != "no evidence"
    moderate = (impact_score_low or 0) >= cfg.moderate_impact and verdict != "no evidence"

    if loan >= R * (1 - cfg.tolerance):
        instrument = "standard_loan"
    elif r.low < impact_supported - cfg.tolerance * R:  # repayment capacity is the limit
        gap = impact_supported - loan
        if strong:
            grant = gap
            instrument = "blended_finance" if loan > 0 else "grant"
            alternatives = [
                {"instrument": "recoverable_grant", "reason": "Part of the gap could be repaid if revenue exceeds plan."},
                {"instrument": "loan_guarantee", "reason": "A guarantee could let a lender finance more of the gap."},
                {"instrument": "project_level_financing", "reason": "Finance the project itself rather than the NGO."},
            ]
            explanation.append(f"Impact is strong and repayment is the limit, so a grant-type amount of {grant:,.0f} "
                               "(within the impact-supported amount) is proposed for review.")
        else:
            instrument = "partial_loan" if loan > 0 else "no_loan_supported"
            if moderate:
                alternatives = [{"instrument": "recoverable_grant",
                                 "reason": "Impact is moderate; a reviewer may consider recoverable support."}]
            explanation.append("Impact evidence is not strong enough to propose grant-type support automatically.")
    else:  # impact evidence or the request itself is the limit
        instrument = "partial_loan" if loan > 0 else "no_loan_supported"
        if verdict == "no evidence":
            explanation.append("The evidence verdict is 'no evidence', so impact-based funding is not supported.")
        elif loan < R:
            explanation.append("Impact evidence does not yet justify the full request.")
        alternatives = [{"instrument": "collect_impact_evidence",
                         "reason": "More evidence could raise the amount the impact assessment supports."}]
    return dict(status="complete", instrument=instrument, loan=loan, grant=grant, loan_range=loan_range,
                binding=binding, alternatives=alternatives, explanation=explanation)


def recommend_financing(
    requested_amount: float,
    impact: ImpactAssessment,
    repayment: RepaymentAssessment,
    config: RecommendationConfig | None = None,
) -> FinancingRecommendation:
    """Builds the financing proposal from the impact and repayment assessments, keeping both ranges visible."""
    d = decide_financing(
        requested_amount, impact.capacity, repayment.loan_capacity,
        impact_score_low=impact.score_conservative, verdict=impact.verdict, config=config,
    )
    origin = _origin(impact.data_origin, repayment.data_origin)
    explanation = list(d["explanation"])
    if impact.status != "assessed":
        explanation.extend(impact.explanation)
    if repayment.status == "insufficient_financial_data":
        explanation.append("Missing financial information: " + "; ".join(repayment.missing_information) + ".")
    if origin == "simulated":
        explanation.insert(0, "SIMULATED DATA - demonstration only, not a real financing proposal.")
    return FinancingRecommendation(
        status=d["status"], instrument=d["instrument"], requested_amount=float(requested_amount),
        recommended_loan=d["loan"], recommended_grant=d["grant"], loan_range=d["loan_range"],
        impact_capacity=impact.capacity, repayment_capacity=repayment.loan_capacity,
        binding_constraint=d["binding"], alternatives=tuple(d["alternatives"]), explanation=tuple(explanation),
        approval_status="pending_review", data_origin=origin, model_version=MODEL_VERSION,
    )


def approve_decision(
    recommendation: FinancingRecommendation,
    *,
    reviewer_id: str,
    reviewer_role: str,
    approved_loan: float,
    approved_grant: float = 0.0,
    rationale: str,
    override_reason: str | None = None,
    config: RecommendationConfig | None = None,
    now: datetime | None = None,
) -> FundingDecision:
    """Records a decision by an authorised reviewer; community input and unreviewed roles cannot approve funds.

    The approved loan may not exceed the optimistic end of the evidence-based
    loan range, and a grant may not exceed the proposed grant, unless the
    reviewer gives a written override reason, which is recorded.
    """
    cfg = config or RecommendationConfig()
    if reviewer_role not in cfg.authorised_roles:
        raise PermissionError(f"role {reviewer_role!r} may not approve funding; allowed: {cfg.authorised_roles}")
    if not reviewer_id or not rationale.strip():
        raise ValueError("reviewer_id and a written rationale are required")
    if recommendation.status == "insufficient_information":
        raise ValueError("cannot approve: the assessments are insufficient")
    loan = finite("approved_loan", approved_loan, minimum=0.0)
    grant = finite("approved_grant", approved_grant, minimum=0.0)
    loan_ceiling = recommendation.loan_range.high if recommendation.loan_range else 0.0
    grant_ceiling = recommendation.recommended_grant or 0.0
    override = loan > loan_ceiling + 1e-9 or grant > grant_ceiling + 1e-9
    if override and not (override_reason and override_reason.strip()):
        raise ValueError("the amount exceeds the evidence-based proposal; a written override_reason is required")
    return FundingDecision(
        reviewer_id=reviewer_id, reviewer_role=reviewer_role, approved_loan=loan, approved_grant=grant,
        rationale=rationale, override=override, override_reason=override_reason if override else None,
        decided_at=(now or datetime.now(timezone.utc)).isoformat(), model_version=recommendation.model_version,
    )
