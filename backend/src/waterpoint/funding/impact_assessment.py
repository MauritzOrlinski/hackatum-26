"""Criterion A: project success and social impact.

Charity-facing summary: this module scores how well a project is likely to be
carried out (E), how much impact is evidenced (I) and how long it will last
(D), and says how sure we are. Missing evidence is reported as missing and
widens the uncertainty; it is never counted as poor performance.

The score combines observational evidence and does not prove that an NGO
caused any improvement.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

import numpy as np

from waterpoint.funding.bayesian_model import beta_posterior
from waterpoint.funding.schemas import VERDICTS, CapacityRange, ImpactAssessment, ImpactInputs
from waterpoint.funding.validation import finite, unit_interval

DIMENSIONS = ("execution", "measured_impact", "durability")
DEFAULT_WEIGHTS = {"execution": 0.25, "measured_impact": 0.50, "durability": 0.25}


@dataclass(frozen=True)
class ImpactConfig:
    """Settings of the impact model. The weights are provisional design choices that need empirical validation."""

    weights: Mapping[str, float] = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    min_coverage: float = 0.5  # share of weight that must be backed by evidence
    capacity_quantile_low: float = 0.10  # risk-averse quantile used for the recommended amount
    capacity_quantile_high: float = 0.90
    min_comparable_projects: int = 5  # fewer comparable projects: no success probability is shown
    prior_alpha: float = 1.0
    prior_beta: float = 1.0
    n_draws: int = 20_000
    seed: int = 42
    model_version: str = "impact-0.2"

    def __post_init__(self) -> None:
        """Checks that the weights are positive and add up to one."""
        if set(self.weights) != set(DIMENSIONS):
            raise ValueError(f"weights need exactly the keys {DIMENSIONS}")
        if any(w < 0 for w in self.weights.values()) or abs(sum(self.weights.values()) - 1.0) > 1e-6:
            raise ValueError("weights must be non-negative and sum to 1")


def normalise_verdict(verdict: str | None) -> str | None:
    """Maps the NGeo evidence wording (with spaces, dashes or underscores) to one standard form."""
    if verdict is None:
        return None
    clean = verdict.strip().lower().replace("_", " ").replace("-", " ")
    if clean not in VERDICTS:
        raise ValueError(f"verdict must be one of {VERDICTS}, got {verdict!r}")
    return clean


def weighted_score(values: Mapping[str, float | None], weights: Mapping[str, float]) -> tuple[float | None, float]:
    """Combines the known dimensions into one score, rescaling the weights, and reports how much weight was backed by evidence."""
    avail = {d: v for d, v in values.items() if v is not None}
    coverage = float(sum(weights[d] for d in avail))
    if coverage <= 0:
        return None, 0.0
    score = sum(weights[d] * v for d, v in avail.items()) / coverage
    return float(max(0.0, min(1.0, score))), coverage


def assess_impact(
    inputs: ImpactInputs,
    *,
    project_budget: float,
    financing_need: float | None = None,
    config: ImpactConfig | None = None,
    prior: tuple[float, float] | None = None,
) -> ImpactAssessment:
    """Estimates how successfully a project will be delivered and how much funding its evidence supports.

    score: weighted E, I and D, rescaled over the dimensions that are known.
    score_interval: 95 % range from seeded simulation in which every unknown
    dimension is treated as completely unknown (uniform 0-1) and known
    dimensions with a standard error are varied within it.
    An inconclusive impact verdict makes I unknown; it is not counted as failure.
    capacity: min(project_budget, financing_need) times the low / central /
    high quantile of the simulated score, so the amount shrinks when evidence
    is thin. A verdict of "no evidence" supports no impact-based funding.
    success_probability appears only with enough comparable projects; pass
    prior=(alpha, beta) from partial pooling to use a group prior.
    """
    cfg = config or ImpactConfig()
    budget = finite("project_budget", project_budget, minimum=0.0)
    need = budget if financing_need is None else finite("financing_need", financing_need, minimum=0.0)
    values = {
        "execution": unit_interval("execution", inputs.execution),
        "measured_impact": unit_interval("measured_impact", inputs.measured_impact),
        "durability": unit_interval("durability", inputs.durability),
    }
    ses = {
        "execution": finite("execution_se", inputs.execution_se, minimum=0.0, optional=True),
        "measured_impact": finite("measured_impact_se", inputs.measured_impact_se, minimum=0.0, optional=True),
        "durability": finite("durability_se", inputs.durability_se, minimum=0.0, optional=True),
    }
    verdict = normalise_verdict(inputs.measured_verdict)
    notes: list[str] = []
    if verdict is None:
        verdict = "inconclusive"
        notes.append("No evidence verdict was supplied, so the measured impact is treated as inconclusive.")
    if verdict == "inconclusive" and values["measured_impact"] is not None:
        values["measured_impact"] = None  # inconclusive is unknown, not failure
        notes.append("The impact verdict is inconclusive: the measured impact is treated as unknown, not as failure.")

    weights = dict(cfg.weights)
    score, coverage = weighted_score(values, weights)
    missing = tuple(d for d in DIMENSIONS if values[d] is None)
    n_comparable = inputs.successes + inputs.failures

    # Success probability from comparable projects (only if enough of them)
    success_p = success_ci = None
    if n_comparable >= cfg.min_comparable_projects:
        a, b = prior if prior is not None else (cfg.prior_alpha, cfg.prior_beta)
        post = beta_posterior(inputs.successes, inputs.failures, a, b, seed=cfg.seed)
        success_p, success_ci = post["expected_success_probability"], post["credible_interval_95"]
    else:
        notes.append(
            f"Only {n_comparable} comparable project(s); at least {cfg.min_comparable_projects} are needed "
            "before a success probability is shown."
        )

    if coverage < cfg.min_coverage:
        explanation = (
            f"Evidence covers only {coverage:.0%} of the model weight (minimum {cfg.min_coverage:.0%}). "
            "The impact assessment is insufficient. This is a gap in the evidence, not a poor result.",
            *notes,
        )
        return ImpactAssessment(
            status="insufficient_evidence", score=None, score_interval=None, score_conservative=None,
            coverage=coverage, missing_dimensions=missing, verdict=verdict,
            success_probability=success_p, success_interval=success_ci, n_comparable_projects=n_comparable,
            data_quality=_quality(coverage, n_comparable, inputs, ses), factors=(), capacity=None,
            explanation=explanation, weights=weights, data_origin=inputs.data_origin,
            model_version=cfg.model_version,
        )

    # Simulation: unknown dimensions are completely unknown; known ones vary within their standard error
    rng = np.random.default_rng(cfg.seed)
    total = np.zeros(cfg.n_draws)
    for dim in DIMENSIONS:
        x, se = values[dim], ses[dim]
        if x is None:
            draw = rng.random(cfg.n_draws)
        elif se:
            draw = np.clip(rng.normal(x, se, cfg.n_draws), 0.0, 1.0)
        else:
            draw = np.full(cfg.n_draws, x)
        total += weights[dim] * draw
    lo, hi = np.quantile(total, [0.025, 0.975])
    q_low, q_mid, q_high = np.quantile(
        total, [cfg.capacity_quantile_low, 0.5, cfg.capacity_quantile_high]
    )
    base = min(budget, need)
    if verdict == "no evidence":
        capacity = CapacityRange(0.0, 0.0, 0.0)
        notes.append("The evidence verdict is 'no evidence', so no impact-based funding is supported.")
    else:
        capacity = CapacityRange(float(base * q_low), float(base * q_mid), float(base * q_high))

    factors = []
    for dim in DIMENSIONS:
        if values[dim] is None:
            factors.append({"dimension": dim, "status": "unknown", "weight": weights[dim],
                            "note": "excluded from the score; widens the interval"})
        else:
            factors.append({"dimension": dim, "status": "known", "weight": weights[dim], "value": values[dim],
                            "share_of_score": weights[dim] * values[dim] / coverage / score if score else 0.0})
    explanation = (
        f"Impact performance score {score:.2f} (95 % interval {lo:.2f}-{hi:.2f}) from {coverage:.0%} "
        f"evidence coverage; conservative score {q_low:.2f}.",
        f"Impact-based funding capacity is based on min(project budget, financing need) = {base:,.0f} "
        f"scaled by the simulated score.",
        *notes,
    )
    return ImpactAssessment(
        status="assessed", score=score, score_interval=(float(lo), float(hi)), score_conservative=float(q_low),
        coverage=coverage, missing_dimensions=missing, verdict=verdict,
        success_probability=success_p, success_interval=success_ci, n_comparable_projects=n_comparable,
        data_quality=_quality(coverage, n_comparable, inputs, ses), factors=tuple(factors), capacity=capacity,
        explanation=explanation, weights=weights, data_origin=inputs.data_origin, model_version=cfg.model_version,
    )


def _quality(coverage: float, n_comparable: int, inputs: ImpactInputs, ses: Mapping[str, float | None]) -> dict:
    """Summarises how complete and how trustworthy the evidence behind an impact estimate is."""
    if coverage >= 1.0 and n_comparable >= 10:
        flag = "high"
    elif coverage >= 0.75:
        flag = "medium"
    else:
        flag = "low"
    return {
        "coverage": coverage,
        "n_comparable_projects": n_comparable,
        "standard_errors_supplied": [d for d, s in ses.items() if s],
        "data_origin": inputs.data_origin,
        "quality_flag": flag,
    }
