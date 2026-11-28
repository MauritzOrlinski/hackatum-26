"""Bayesian estimates of project success rates, with partial pooling between groups.

Charity-facing summary: after seeing how comparable projects turned out, this
module says how likely a similar project is to succeed and how sure we are. An
NGO with little history is pulled toward the average of similar groups instead
of being trusted as much as one with a long record.

These are statistical estimates from past projects, not guarantees.
"""

from __future__ import annotations

from typing import Mapping

import numpy as np

from waterpoint.funding.validation import finite, whole_number

SEED = 42
N_DRAWS = 200_000


def beta_posterior(
    successes: int,
    failures: int,
    alpha: float = 1.0,
    beta: float = 1.0,
    *,
    seed: int = SEED,
    n_draws: int = N_DRAWS,
) -> dict:
    """Updates what we believe about a project success rate after seeing comparable projects.

    Prior Beta(alpha, beta) plus observed counts gives Beta(alpha + successes,
    beta + failures). The 95 % credible interval comes from seeded sampling, so
    results are reproducible.
    """
    s = whole_number("successes", successes)
    f = whole_number("failures", failures)
    a0 = finite("alpha", alpha, minimum=1e-9)
    b0 = finite("beta", beta, minimum=1e-9)
    a, b = a0 + s, b0 + f
    draws = np.random.default_rng(seed).beta(a, b, size=n_draws)
    lo, hi = np.quantile(draws, [0.025, 0.975])
    return {
        "alpha": a,
        "beta": b,
        "expected_success_probability": a / (a + b),
        "credible_interval_95": (float(lo), float(hi)),
        "n_observations": s + f,
    }


def estimate_prior_strength(
    groups: Mapping[str, tuple[int, int]],
    *,
    default: float = 10.0,
    minimum: float = 1.0,
    maximum: float = 1000.0,
) -> tuple[float, str]:
    """Estimates how strongly groups should be pulled toward the overall average.

    Rough method of moments: the spread of group success rates beyond what
    chance alone explains sets the strength. With fewer than three groups that
    have data, a documented default is used instead. A larger number means
    stronger pooling.
    """
    rates, sizes = [], []
    for s, f in groups.values():
        n = s + f
        if n > 0:
            rates.append(s / n)
            sizes.append(n)
    if len(rates) < 3:
        return default, "default (fewer than 3 groups with data)"
    total_s = sum(s for s, _ in groups.values())
    total_n = sum(s + f for s, f in groups.values())
    p = min(max(total_s / total_n, 0.01), 0.99)
    sampling = float(np.mean(p * (1 - p) / np.asarray(sizes)))
    tau2 = float(np.var(rates, ddof=1)) - sampling
    if tau2 <= 1e-9:
        return maximum, "method of moments (no variation beyond chance)"
    kappa = p * (1 - p) / tau2 - 1
    return float(min(max(kappa, minimum), maximum)), "method of moments"


def pooled_beta_posteriors(
    groups: Mapping[str, tuple[int, int]],
    *,
    kappa: float | None = None,
    seed: int = SEED,
) -> dict[str, dict]:
    """Estimates each group's success rate while sharing strength between groups (partial pooling).

    groups maps a name (country, sector, NGO) to (successes, failures). Each
    group gets the prior Beta(mu * kappa, (1 - mu) * kappa), where mu is the
    overall success rate. Groups with few projects stay close to mu; groups
    with many projects follow their own record. shrinkage_weight is the share
    of the estimate that comes from the shared prior.
    """
    if not groups:
        raise ValueError("groups must not be empty")
    total_s = sum(whole_number("successes", s) for s, _ in groups.values())
    total_f = sum(whole_number("failures", f) for _, f in groups.values())
    total = total_s + total_f
    mu = 0.5 if total == 0 else min(max(total_s / total, 0.01), 0.99)
    if kappa is None:
        k, basis = estimate_prior_strength(groups)
    else:
        k, basis = finite("kappa", kappa, minimum=1e-6), "given"
    out: dict[str, dict] = {}
    for name, (s, f) in groups.items():
        post = beta_posterior(s, f, alpha=mu * k, beta=(1 - mu) * k, seed=seed)
        post.update(
            shrinkage_weight=k / (k + s + f),
            pooled_mean=mu,
            prior_strength=k,
            prior_basis=basis,
        )
        out[name] = post
    return out
