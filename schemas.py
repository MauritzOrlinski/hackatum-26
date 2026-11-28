"""Shared data structures for NGeo Impact Finance.

Charity-facing summary: these records keep the two assessments (project impact
and repayment capacity) in separate objects, and carry uncertainty, missing
information and the real-or-simulated label with every number.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, is_dataclass
from typing import Any, Literal, Mapping

DataOrigin = Literal["observed", "simulated", "unverified"]
VERDICTS = ("evidence found", "inconclusive", "no evidence")


@dataclass(frozen=True)
class CapacityRange:
    """Holds a conservative, central and optimistic amount so uncertainty travels with the number."""

    low: float
    central: float
    high: float

    def __post_init__(self) -> None:
        """Keeps the three amounts in order so a range can never contradict itself."""
        if not (self.low <= self.central + 1e-9 and self.central <= self.high + 1e-9):
            raise ValueError("CapacityRange needs low <= central <= high")


@dataclass(frozen=True)
class ImpactInputs:
    """Evidence about one NGO project for the impact assessment; None means not known."""

    execution: float | None = None  # E, 0-1
    measured_impact: float | None = None  # I, 0-1
    durability: float | None = None  # D, 0-1
    execution_se: float | None = None  # optional standard errors on the same 0-1 scale
    measured_impact_se: float | None = None
    durability_se: float | None = None
    measured_verdict: str | None = None  # NGeo evidence verdict for the measured impact
    successes: int = 0  # comparable projects judged successful
    failures: int = 0  # comparable projects judged unsuccessful
    data_origin: DataOrigin = "unverified"
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class ImpactAssessment:
    """Result of Criterion A: how well a project is likely to be executed and what impact is evidenced."""

    status: Literal["assessed", "insufficient_evidence"]
    score: float | None
    score_interval: tuple[float, float] | None
    score_conservative: float | None
    coverage: float
    missing_dimensions: tuple[str, ...]
    verdict: str
    success_probability: float | None
    success_interval: tuple[float, float] | None
    n_comparable_projects: int
    data_quality: Mapping[str, Any]
    factors: tuple[Mapping[str, Any], ...]
    capacity: CapacityRange | None
    explanation: tuple[str, ...]
    weights: Mapping[str, float]
    data_origin: str
    model_version: str


@dataclass(frozen=True)
class LoanTerms:
    """The loan being requested: amount, interest, length, grace period, fees or an explicit schedule."""

    amount: float
    annual_rate: float  # decimal, 0.08 means 8 % a year
    years: int
    grace_years: int = 0  # interest-only years at the start
    upfront_fee_pct: float = 0.0  # share of the amount, paid in year 1
    annual_fee_pct: float = 0.0  # share of the outstanding balance, paid every year
    custom_schedule: tuple[float, ...] | None = None  # explicit yearly payments for `amount`

    def __post_init__(self) -> None:
        """Rejects loan terms that cannot describe a real repayment schedule."""
        if self.amount < 0 or self.annual_rate < 0 or self.years < 1:
            raise ValueError("amount and rate must be >= 0 and years >= 1")
        if not 0 <= self.grace_years < self.years:
            raise ValueError("grace_years must be at least 0 and shorter than years")
        if self.upfront_fee_pct < 0 or self.annual_fee_pct < 0:
            raise ValueError("fees must be >= 0")
        if self.custom_schedule is not None:
            if len(self.custom_schedule) != self.years or any(p < 0 for p in self.custom_schedule):
                raise ValueError("custom_schedule needs one non-negative payment per year")
            if self.amount <= 0:
                raise ValueError("custom_schedule needs a positive amount")


@dataclass(frozen=True)
class FinancialProfile:
    """What an NGO's financial documents show; every field may be None when the document is missing."""

    annual_income: float | None = None
    annual_expenditure: float | None = None  # excluding debt service
    operating_costs: float | None = None  # excluding debt service
    cfads: float | None = None  # cash flow available for debt service, if reported directly
    historical_cfads: tuple[float, ...] = ()  # oldest first
    available_cash: float | None = None
    current_assets: float | None = None
    current_liabilities: float | None = None
    existing_debt_service: float | tuple[float, ...] | None = None  # per year; 0 is a real answer, None is unknown
    confirmed_income_share: float | None = None  # share of income under contract or confirmed grants
    guarantee_amount: float | None = None
    data_origin: DataOrigin = "unverified"


@dataclass(frozen=True)
class RepaymentAssessment:
    """Result of Criterion B: whether the NGO can realistically repay the requested loan."""

    status: Literal["assessed", "insufficient_financial_data", "no_cash_flow_capacity"]
    cfads: float | None
    cfads_basis: str | None
    requested_amount: float
    dscr_min: float | None
    dscr_average: float | None
    dscr_interval: tuple[float, float] | None
    max_affordable_loan_deterministic: float | None
    loan_capacity: CapacityRange | None
    scenario_repayment_rate: float | None
    scenario_rate_range: tuple[float, float] | None
    repayment_probability: Mapping[str, Any] | None
    probability_basis: str
    risk_category: str
    risk_factors: tuple[str, ...]
    missing_information: tuple[str, ...]
    explanation: tuple[str, ...]
    simulation: Mapping[str, Any]
    data_origin: str
    model_version: str


@dataclass(frozen=True)
class FinancingRecommendation:
    """The combined financing proposal, built from the two assessments only at this last step."""

    status: Literal["complete", "provisional", "insufficient_information"]
    instrument: str
    requested_amount: float
    recommended_loan: float | None
    recommended_grant: float | None
    loan_range: CapacityRange | None
    impact_capacity: CapacityRange | None
    repayment_capacity: CapacityRange | None
    binding_constraint: str | None
    alternatives: tuple[Mapping[str, str], ...]
    explanation: tuple[str, ...]
    approval_status: str  # always "pending_review" until an authorised reviewer decides
    data_origin: str
    model_version: str


@dataclass(frozen=True)
class FundingDecision:
    """A recorded decision by an authorised reviewer; community input can never create one."""

    reviewer_id: str
    reviewer_role: str
    approved_loan: float
    approved_grant: float
    rationale: str
    override: bool
    override_reason: str | None
    decided_at: str
    model_version: str


def as_dict(obj: Any) -> Any:
    """Turns any result into plain JSON-ready data (tuples become lists, numbers become floats)."""
    if is_dataclass(obj) and not isinstance(obj, type):
        return as_dict(asdict(obj))
    if isinstance(obj, Mapping):
        return {k: as_dict(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [as_dict(v) for v in obj]
    if hasattr(obj, "item") and not isinstance(obj, (str, bytes)):
        return obj.item()
    return obj
