"""Compatibility layer: the original NGeo Impact Finance engine classes, now backed by the full models.

Charity-facing summary: code written against the first version of the engine
keeps working, but it now gets the corrected calculations (real DSCR, honest
handling of missing data, no automatic grants for weak projects).
"""

from __future__ import annotations

from typing import Any, Dict, Optional

import numpy as np

from waterpoint.funding.bayesian_model import beta_posterior
from waterpoint.funding.impact_assessment import DEFAULT_WEIGHTS, weighted_score
from waterpoint.funding.recommendation import decide_financing
from waterpoint.funding.repayment_assessment import max_affordable_loan, unit_debt_service
from waterpoint.funding.schemas import CapacityRange
from waterpoint.funding.validation import finite, unit_interval

_LABELS = {"standard_loan": "Standard Loan", "blended_finance": "Blended Finance (Loan + Grant)"}


class ImpactAssessmentEngine:
    """Criterion A in its original single-call form; see impact_assessment.assess_impact for the full model."""

    @staticmethod
    def calculate_impact_score(
        execution: Optional[float],
        measured_impact: Optional[float],
        durability: Optional[float],
        weights: Optional[Dict[str, float]] = None,
    ) -> float:
        """Calculates the impact score S between 0 and 1, rescaling the weights over the dimensions that are known.

        Default weights S = 0.25E + 0.50I + 0.25D. An unknown dimension is left
        out, never counted as zero. At least one dimension is required.
        """
        values = {
            "execution": unit_interval("execution", execution),
            "measured_impact": unit_interval("measured_impact", measured_impact),
            "durability": unit_interval("durability", durability),
        }
        score, _ = weighted_score(values, weights or DEFAULT_WEIGHTS)
        if score is None:
            raise ValueError("at least one of execution, measured_impact, durability is required")
        return score

    @staticmethod
    def update_bayesian_success_probability(
        alpha: float, beta_param: float, successes: int, failures: int
    ) -> Dict[str, Any]:
        """Updates the Beta distribution with observed successes and failures and adds a 95 % credible interval."""
        return beta_posterior(successes, failures, alpha, beta_param)


class FinancialReliabilityEngine:
    """Criterion B in its original single-call form; see repayment_assessment.assess_repayment for the full model."""

    @staticmethod
    def calculate_dscr(cfads: float, total_debt_service: float) -> Optional[float]:
        """Calculates DSCR = CFADS / total debt service, or None when there is no debt service."""
        if total_debt_service <= 0:
            return None
        return cfads / total_debt_service

    @staticmethod
    def assess_repayment_capacity(
        cfads: Optional[float],
        requested_amount: float,
        interest_rate: float,
        duration_years: int,
        target_dscr: float = 1.25,
    ) -> Dict[str, Any]:
        """Estimates the largest affordable loan from cash flow and the DSCR of the requested loan on a level annuity schedule.

        interest_rate is a decimal (0.08 for 8 %). The DSCR returned is the
        minimum over the repayment years for the amount actually requested.
        Unknown cash flow gives "insufficient_financial_data"; zero or negative
        cash flow gives "no_cash_flow_capacity". Existing debt and fees are
        not part of this simple form; use assess_repayment for those.
        """
        if cfads is None:
            return {"status": "insufficient_financial_data", "max_affordable_loan": None, "dscr": None}
        cfads = finite("cfads", cfads)
        rate = finite("interest_rate", interest_rate, minimum=0.0, maximum=1.0)
        years = int(finite("duration_years", duration_years, minimum=1))
        if cfads <= 0:
            return {"status": "no_cash_flow_capacity", "max_affordable_loan": 0.0, "dscr": None}
        unit = unit_debt_service(rate, years)
        flat = np.full(years, cfads)
        max_loan = max_affordable_loan(flat, np.zeros(years), unit, target_dscr)
        requested = finite("requested_amount", requested_amount, minimum=0.0)
        dscr = float(np.min(flat / (unit * requested))) if requested > 0 else None
        return {
            "status": "assessed",
            "max_affordable_loan": round(max_loan, 2),
            "dscr": None if dscr is None else round(dscr, 2),
        }


class FinancingRecommendationEngine:
    """Combines the two criteria in the original single-call form; see recommendation.recommend_financing for the full model."""

    @staticmethod
    def generate_recommendation(
        requested_amount: float,
        impact_score: float,
        max_affordable_loan: float,
        project_budget: float,
    ) -> Dict[str, Any]:
        """Determines the loan and grant structure from a single impact score and a single affordable-loan figure.

        Impact-based capacity is min(project budget, requested amount) times the
        score. The loan is the minimum of that, the affordable loan and the
        request. A grant is proposed only when repayment capacity is the limit
        and impact is strong, and never above the impact-supported amount. A
        low impact score no longer produces a grant for the full request.
        """
        score = unit_interval("impact_score", impact_score, optional=False)
        base = min(finite("project_budget", project_budget, minimum=0.0),
                   finite("requested_amount", requested_amount, minimum=1e-9))
        impact_cap = CapacityRange(base * score, base * score, base * score)
        afford = max(0.0, finite("max_affordable_loan", max_affordable_loan))
        d = decide_financing(requested_amount, impact_cap, CapacityRange(afford, afford, afford),
                             impact_score_low=score, verdict=None)
        code = d["instrument"]
        return {
            "requested_amount": requested_amount,
            "impact_score": score,
            "impact_based_capacity": round(impact_cap.low, 2),
            "max_affordable_loan": round(afford, 2),
            "recommended_loan": round(d["loan"] or 0.0, 2),
            "recommended_grant": round(d["grant"] or 0.0, 2),
            "financing_instrument": _LABELS.get(code, code.replace("_", " ").capitalize()),
            "instrument_code": code,
            "alternatives": d["alternatives"],
            "explanation": d["explanation"],
        }
