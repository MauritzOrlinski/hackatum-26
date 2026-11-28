"""Monte Carlo stress test of an NGO's loan repayment.

Charity-facing summary: this module replays an NGO's future cash flow thousands
of times with random income swings, late funding and unexpected costs, and
counts how often the loan could be repaid on time.

The result is a scenario-based stress test built on stated assumptions. It is
not a statistically validated probability of default, because that would need
historical repayment records.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

from waterpoint.funding.validation import finite, whole_number


@dataclass(frozen=True)
class SimulationConfig:
    """Assumptions of the stress test. Each number is a stated design choice, not a measured value."""

    n_sims: int = 10_000
    seed: int = 42
    revenue_volatility: float = 0.20  # used unless it can be estimated from history
    p_funding_delay: float = 0.15  # chance per year that part of the income arrives a year late
    delay_share: float = 0.50  # share of that year's income that is delayed
    p_cost_shock: float = 0.10  # chance per year of an unexpected cost
    cost_shock_mean_frac: float = 0.10  # mean size of the shock as a share of the cost base
    target_dscr: float = 1.25
    # Loan capacity is reported at these shares of scenarios repaid on time: conservative, central, optimistic.
    reliability_levels: tuple[float, float, float] = (0.90, 0.75, 0.60)
    sensitivity_factors: tuple[float, float] = (0.5, 1.5)  # volatility multipliers for the sensitivity band

    def __post_init__(self) -> None:
        """Checks that every assumption is inside a sensible range."""
        whole_number("n_sims", self.n_sims, minimum=100)
        finite("revenue_volatility", self.revenue_volatility, minimum=0.0, maximum=3.0)
        for name in ("p_funding_delay", "delay_share", "p_cost_shock"):
            finite(name, getattr(self, name), minimum=0.0, maximum=1.0)
        lo, mid, hi = self.reliability_levels
        if not (0.0 < hi <= mid <= lo < 1.0):
            raise ValueError("reliability_levels must satisfy 0 < optimistic <= central <= conservative < 1")
        finite("cost_shock_mean_frac", self.cost_shock_mean_frac, minimum=0.0)
        finite("target_dscr", self.target_dscr, minimum=0.5)


@dataclass(frozen=True)
class SimulationResult:
    """Summary of one stress test: how often the loan is repaid and how much loan the scenarios support."""

    n_sims: int
    seed: int
    repayment_rate: float
    rate_range: tuple[float, float]
    dscr_min_interval: tuple[float, float] | None
    loan_low: float
    loan_central: float
    loan_high: float
    ending_cash_p05: float
    assumptions: dict


def _paths(
    income: np.ndarray,
    opex: np.ndarray,
    cost_base: np.ndarray,
    volatility: float,
    cfg: SimulationConfig,
) -> np.ndarray:
    """Draws random yearly cash flows available for debt service, one row per scenario."""
    rng = np.random.default_rng(cfg.seed)
    n, years = cfg.n_sims, len(income)
    sigma = volatility
    mult = rng.lognormal(mean=-0.5 * sigma**2, sigma=sigma, size=(n, years)) if sigma > 0 else np.ones((n, years))
    eff = income * mult
    delayed = eff * cfg.delay_share * (rng.random((n, years)) < cfg.p_funding_delay)
    eff = eff - delayed
    eff[:, 1:] += delayed[:, :-1]  # delayed income arrives next year; income delayed past the last year is lost
    occurs = rng.random((n, years)) < cfg.p_cost_shock
    shock = rng.exponential(1.0, size=(n, years)) * cfg.cost_shock_mean_frac * cost_base * occurs
    return eff - opex - shock


def simulate_repayment(
    *,
    income: np.ndarray,
    opex: np.ndarray,
    existing_ds: np.ndarray,
    new_ds: np.ndarray,
    unit_ds: np.ndarray,
    opening_cash: float,
    cost_base: np.ndarray,
    loan_cap: float,
    config: SimulationConfig | None = None,
    income_volatility: float | None = None,
) -> SimulationResult:
    """Runs the repayment stress test for the requested loan and returns summary figures.

    Each scenario starts with opening_cash. Every year it adds the simulated
    cash flow, pays existing and new debt service, and records a missed payment
    if the balance would go negative. repayment_rate is the share of scenarios
    with no missed payment. The loan capacity figures are the largest loans
    (never above loan_cap, the DSCR-based limit) that are repaid on time in at
    least the conservative, central and optimistic share of scenarios (default
    90 %, 75 %, 60 %), found by bisection on the same simulated paths.
    A sensitivity band reruns the test with lower and higher volatility.
    """
    cfg = config or SimulationConfig()
    vol = cfg.revenue_volatility if income_volatility is None else income_volatility
    due = existing_ds + new_ds

    def run(v: float) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Replays all scenarios at one volatility and returns per-scenario results."""
        cf = _paths(income, opex, cost_base, v, cfg)
        balance = np.full(cfg.n_sims, float(opening_cash))
        failed = np.zeros(cfg.n_sims, dtype=bool)
        for t in range(cf.shape[1]):
            balance = balance + cf[:, t] - due[t]
            failed |= balance < 0
            balance = np.maximum(balance, 0.0)
        return cf, failed, balance, due

    cf, failed, ending_cash, _ = run(vol)
    rate = float(1.0 - failed.mean())
    rates = [rate]
    for factor in cfg.sensitivity_factors:
        _, f2, _, _ = run(vol * factor)
        rates.append(float(1.0 - f2.mean()))

    valid = due > 1e-12
    dscr_interval = None
    if valid.any():
        dscr_min = np.min(cf[:, valid] / due[valid], axis=1)
        lo, hi = np.quantile(dscr_min, [0.025, 0.975])
        dscr_interval = (float(lo), float(hi))

    def fails(loan: float) -> float:
        """Gives the share of scenarios with a missed payment if this much were borrowed."""
        balance = np.full(cfg.n_sims, float(opening_cash))
        failed = np.zeros(cfg.n_sims, dtype=bool)
        for t in range(cf.shape[1]):
            balance = balance + cf[:, t] - existing_ds[t] - loan * unit_ds[t]
            failed |= balance < 0
            balance = np.maximum(balance, 0.0)
        return float(failed.mean())

    def capacity_at(level: float) -> float:
        """Finds the largest loan that is repaid on time in at least this share of scenarios."""
        allowed = 1.0 - level
        if loan_cap <= 0 or fails(0.0) > allowed:
            return 0.0
        if fails(loan_cap) <= allowed:
            return float(loan_cap)
        lo, hi = 0.0, float(loan_cap)
        for _ in range(40):
            mid = 0.5 * (lo + hi)
            lo, hi = (mid, hi) if fails(mid) <= allowed else (lo, mid)
        return lo

    q_low, q_mid, q_high = (capacity_at(level) for level in cfg.reliability_levels)

    return SimulationResult(
        n_sims=cfg.n_sims, seed=cfg.seed, repayment_rate=rate,
        rate_range=(min(rates), max(rates)), dscr_min_interval=dscr_interval,
        loan_low=float(q_low), loan_central=float(q_mid), loan_high=float(q_high),
        ending_cash_p05=float(np.quantile(ending_cash, 0.05)),
        assumptions={**asdict(cfg), "income_volatility_used": float(vol)},
    )
