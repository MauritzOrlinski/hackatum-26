"""Criterion B: financial reliability and loan repayment.

Charity-facing summary: this module checks whether an NGO's cash flow can carry
the repayment schedule of a requested loan, together with the debt it already
has, and how much loan would be affordable.

It is separate from the impact assessment on purpose: a very effective NGO can
still lack the cash flow to repay a loan. Missing financial documents lead to
"insufficient financial data", never to an invented number or an automatic
"unreliable" label.
"""

from __future__ import annotations

import math

import numpy as np

from waterpoint.funding.bayesian_model import beta_posterior
from waterpoint.funding.monte_carlo import SimulationConfig, simulate_repayment
from waterpoint.funding.schemas import CapacityRange, FinancialProfile, LoanTerms, RepaymentAssessment
from waterpoint.funding.validation import finite

MODEL_VERSION = "repayment-0.2"
MIN_HISTORICAL_LOANS = 30


def unit_debt_service(
    rate: float,
    years: int,
    grace_years: int = 0,
    annual_fee_pct: float = 0.0,
    upfront_fee_pct: float = 0.0,
) -> np.ndarray:
    """Gives the yearly payment per 1 unit borrowed, following the real repayment schedule.

    Grace years pay interest only; the remaining years repay principal as a
    level annuity. Annual fees apply to the outstanding balance and the
    upfront fee is added to year 1.
    """
    m = years - grace_years
    level = 1.0 / m if rate == 0 else rate / (1.0 - (1.0 + rate) ** -m)
    balance, out = 1.0, np.zeros(years)
    for t in range(years):
        interest, fee = balance * rate, balance * annual_fee_pct
        principal = 0.0 if t < grace_years else min(level - interest, balance)
        out[t] = interest + fee + principal
        balance -= principal
    out[0] += upfront_fee_pct
    return out


def schedule_per_unit(terms: LoanTerms) -> np.ndarray:
    """Turns the loan terms into yearly payments per 1 unit borrowed, using a custom schedule if one was given."""
    if terms.custom_schedule is not None:
        return np.asarray(terms.custom_schedule, dtype=float) / terms.amount
    return unit_debt_service(
        terms.annual_rate, terms.years, terms.grace_years, terms.annual_fee_pct, terms.upfront_fee_pct
    )


def max_affordable_loan(cfads: np.ndarray, existing_ds: np.ndarray, unit_ds: np.ndarray, target_dscr: float) -> float:
    """Finds the largest loan whose schedule keeps DSCR at the target in every year, after existing debt."""
    ok = unit_ds > 1e-12
    if not ok.any():
        return math.inf
    room = cfads[ok] / target_dscr - existing_ds[ok]
    return float(max(0.0, np.min(room / unit_ds[ok])))


def derive_cfads(profile: FinancialProfile) -> tuple[float | None, str | None]:
    """Works out cash flow available for debt service from the documents provided, and says which way it was derived."""
    if profile.cfads is not None:
        return float(profile.cfads), "reported CFADS"
    if profile.annual_income is not None and profile.operating_costs is not None:
        return float(profile.annual_income - profile.operating_costs), "income minus operating costs"
    if profile.annual_income is not None and profile.annual_expenditure is not None:
        return float(profile.annual_income - profile.annual_expenditure), "income minus expenditure (excluding debt service)"
    if len(profile.historical_cfads) >= 3:
        return float(np.mean(profile.historical_cfads[-3:])), "average of the last three years of reported cash flow"
    return None, None


def _existing_schedule(profile: FinancialProfile, years: int) -> np.ndarray | None:
    """Expands the NGO's existing debt service into one amount per year (None if it is unknown)."""
    ds = profile.existing_debt_service
    if ds is None:
        return None
    if isinstance(ds, (int, float)):
        return np.full(years, float(ds))  # a single figure is assumed to continue every year (cautious)
    arr = np.zeros(years)
    n = min(years, len(ds))
    arr[:n] = ds[:n]  # beyond the listed years existing debt is assumed repaid
    return arr


def _income_volatility(profile: FinancialProfile, cfads: float, income: float, cfg: SimulationConfig) -> tuple[float, str]:
    """Estimates income volatility from at least four years of history, or falls back to the stated assumption."""
    hist = np.asarray(profile.historical_cfads, dtype=float)
    if len(hist) >= 4 and abs(hist.mean()) > 1e-9 and income > 0:
        cf_vol = float(np.std(hist, ddof=1) / abs(hist.mean()))
        vol = float(min(max(cf_vol * abs(cfads) / income, 0.05), 1.0))
        return vol, "estimated from historical cash flow"
    return cfg.revenue_volatility, "assumed (not enough history to estimate)"


def risk_category(dscr_min: float | None, rate: float | None, target_dscr: float = 1.25) -> str:
    """Sorts the stress-test result into a plain risk band; this is a screening label, not a credit rating."""
    if dscr_min is None or rate is None:
        return "unassessed"
    if dscr_min >= target_dscr and rate >= 0.90:
        return "low"
    if dscr_min >= 1.0 and rate >= 0.75:
        return "moderate"
    if rate >= 0.50:
        return "elevated"
    return "high"


def assess_repayment(
    profile: FinancialProfile,
    terms: LoanTerms,
    *,
    config: SimulationConfig | None = None,
    calibration: tuple[int, int] | None = None,
) -> RepaymentAssessment:
    """Judges whether an NGO can repay a requested loan and how large a loan its cash flow supports.

    Without CFADS (or the income and cost figures to derive it) or without a
    stated existing debt service the result is "insufficient_financial_data"
    and no number is invented. Zero or negative CFADS is a real finding
    ("no_cash_flow_capacity").
    DSCR uses the actual repayment schedule plus existing debt. The affordable
    loan is the largest one that keeps DSCR at the target in every year. A
    Monte Carlo stress test adds a scenario repayment rate and a loan capacity
    range: the largest loan repaid on time in at least 90 %, 75 % and 60 % of
    scenarios, never above the DSCR-based limit. repayment_probability is given only when calibration
    (n_loans, n_repaid) from comparable historical loans is supplied with at
    least 30 loans; otherwise only the scenario figures exist.
    """
    cfg = config or SimulationConfig()
    years = terms.years
    cfads, basis = derive_cfads(profile)
    existing = _existing_schedule(profile, years)

    missing = []
    if cfads is None:
        missing.append("cash flow (CFADS, or income plus operating costs, or 3+ years of cash-flow history)")
    if existing is None:
        missing.append("existing debt service (enter 0 if the NGO has no debt)")
    if profile.available_cash is None:
        missing.append("available cash (treated as 0 in the stress test)")
    label = "SIMULATED DATA - demonstration only. " if profile.data_origin == "simulated" else ""

    def empty(status: str, text: str, risk: str = "unassessed") -> RepaymentAssessment:
        """Builds a result that carries no numbers, only the reason and what is missing."""
        return RepaymentAssessment(
            status=status, cfads=cfads, cfads_basis=basis, requested_amount=terms.amount, dscr_min=None,
            dscr_average=None, dscr_interval=None, max_affordable_loan_deterministic=None, loan_capacity=None,
            scenario_repayment_rate=None, scenario_rate_range=None, repayment_probability=None,
            probability_basis="none", risk_category=risk, risk_factors=(), missing_information=tuple(missing),
            explanation=(label + text,), simulation={}, data_origin=profile.data_origin, model_version=MODEL_VERSION,
        )

    if cfads is None or existing is None:
        return empty(
            "insufficient_financial_data",
            "Insufficient financial data. This is not a negative finding about the NGO; "
            "the missing documents are listed.",
        )
    if cfads <= 0:
        out = empty(
            "no_cash_flow_capacity",
            f"Cash flow available for debt service is {cfads:,.0f}, so no new loan is affordable from operations.",
            risk="high",
        )
        return RepaymentAssessment(**{**out.__dict__, "max_affordable_loan_deterministic": 0.0,
                                      "loan_capacity": CapacityRange(0.0, 0.0, 0.0)})

    unit = schedule_per_unit(terms)
    new_ds = unit * terms.amount
    cf_arr = np.full(years, cfads)
    due = existing + new_ds
    with np.errstate(divide="ignore", invalid="ignore"):
        dscr_t = np.where(due > 1e-12, cf_arr / due, np.inf)
    finite_d = dscr_t[np.isfinite(dscr_t)]
    dscr_min = float(finite_d.min()) if finite_d.size else None
    dscr_avg = float(finite_d.mean()) if finite_d.size else None
    det_max = max_affordable_loan(cf_arr, existing, unit, cfg.target_dscr)

    income = float(profile.annual_income) if profile.annual_income is not None else float(cfads)
    opex_val = profile.operating_costs if profile.operating_costs is not None else profile.annual_expenditure
    opex = float(opex_val) if opex_val is not None else max(income - cfads, 0.0)
    vol, vol_basis = _income_volatility(profile, cfads, income, cfg)
    sim = simulate_repayment(
        income=np.full(years, income), opex=np.full(years, opex), existing_ds=existing, new_ds=new_ds,
        unit_ds=unit, opening_cash=float(profile.available_cash or 0.0),
        cost_base=np.full(years, opex if opex > 0 else abs(cfads)), loan_cap=det_max, config=cfg,
        income_volatility=vol,
    )

    repay_prob = None
    prob_basis = "scenario stress test under stated assumptions; not a validated probability of default"
    if calibration is not None:
        n_loans, n_repaid = calibration
        if n_loans >= MIN_HISTORICAL_LOANS:
            post = beta_posterior(int(n_repaid), int(n_loans - n_repaid), seed=cfg.seed)
            repay_prob = {"estimate": post["expected_success_probability"],
                          "interval_95": post["credible_interval_95"], "n_loans": int(n_loans),
                          "basis": "repayment record of comparable historical loans (partner data)"}
            prob_basis = "historical comparable loans; the stress test shows this NGO's scenarios"

    category = "no_loan_requested" if terms.amount == 0 else risk_category(dscr_min, sim.repayment_rate, cfg.target_dscr)
    factors = []
    if dscr_min is not None and dscr_min < cfg.target_dscr:
        factors.append(f"Minimum DSCR {dscr_min:.2f} is below the target {cfg.target_dscr:.2f}.")
    opening_cash = float(profile.available_cash or 0.0)
    if opex > 0 and opening_cash < opex / 4:
        factors.append("Cash reserve covers less than three months of operating costs.")
    if existing.max() > 0.5 * cfads:
        factors.append("Existing debt service already uses over half of the cash flow.")
    if profile.confirmed_income_share is not None and profile.confirmed_income_share < 0.5:
        factors.append("Less than half of the income is contracted or confirmed.")
    if sim.repayment_rate < 0.75:
        factors.append(f"Only {sim.repayment_rate:.0%} of stress scenarios repay the loan on time.")

    explanation = (
        label + f"CFADS {cfads:,.0f} ({basis}); minimum DSCR for the requested loan {dscr_min:.2f}." if dscr_min is not None
        else label + f"CFADS {cfads:,.0f} ({basis}); the request adds no repayments.",
        f"Largest loan keeping DSCR at {cfg.target_dscr:.2f} each year: {det_max:,.0f} "
        f"(loan repaid on time in 90 % / 75 % / 60 % of scenarios: "
        f"{sim.loan_low:,.0f} / {sim.loan_central:,.0f} / {sim.loan_high:,.0f}).",
        f"Stress test: {sim.n_sims:,} scenarios, income volatility {vol:.0%} ({vol_basis}); "
        f"{sim.repayment_rate:.0%} repay on time (sensitivity {sim.rate_range[0]:.0%}-{sim.rate_range[1]:.0%}).",
    )
    return RepaymentAssessment(
        status="assessed", cfads=cfads, cfads_basis=basis, requested_amount=terms.amount, dscr_min=dscr_min,
        dscr_average=dscr_avg, dscr_interval=sim.dscr_min_interval, max_affordable_loan_deterministic=det_max,
        loan_capacity=CapacityRange(sim.loan_low, sim.loan_central, sim.loan_high),
        scenario_repayment_rate=sim.repayment_rate, scenario_rate_range=sim.rate_range,
        repayment_probability=repay_prob, probability_basis=prob_basis, risk_category=category,
        risk_factors=tuple(factors), missing_information=tuple(missing), explanation=explanation,
        simulation={**sim.assumptions, "income_volatility_basis": vol_basis, "ending_cash_p05": sim.ending_cash_p05},
        data_origin=profile.data_origin, model_version=MODEL_VERSION,
    )
