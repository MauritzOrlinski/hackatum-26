"""NGeo Impact Finance: evidence-based financing proposals from two independent assessments.

Charity-facing summary: project impact (Criterion A) and repayment capacity
(Criterion B) are measured separately and combined only in recommendation.py.
"""

from waterpoint.funding.bayesian_model import beta_posterior, pooled_beta_posteriors
from waterpoint.funding.community import (
    CommunityConfig, CommunitySuggestion, blend_proposal, hash_participant, summarise_community,
)
from waterpoint.funding.impact_assessment import ImpactConfig, assess_impact
from waterpoint.funding.monte_carlo import SimulationConfig
from waterpoint.funding.recommendation import approve_decision, recommend_financing
from waterpoint.funding.repayment_assessment import assess_repayment
from waterpoint.funding.schemas import FinancialProfile, ImpactInputs, LoanTerms, as_dict

__all__ = [
    "CommunityConfig", "CommunitySuggestion", "FinancialProfile", "ImpactConfig", "ImpactInputs", "LoanTerms",
    "SimulationConfig", "approve_decision", "as_dict", "assess_impact", "assess_repayment", "beta_posterior",
    "blend_proposal", "hash_participant", "pooled_beta_posteriors", "recommend_financing", "summarise_community",
]
