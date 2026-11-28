"""Phase 5: community financing suggestions.

Charity-facing summary: visitors can suggest how much a project should be
financed. We summarise those suggestions with the median, which a few extreme
or fake entries cannot move much, and look for unusual patterns.

Community input is advice only. It can adjust a proposal within the range the
evidence supports, and it can never approve or transfer funds.
"""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable

import numpy as np

from waterpoint.funding.validation import finite


@dataclass(frozen=True)
class CommunitySuggestion:
    """One participant's suggested financing amount for one project."""

    project_id: str
    participant_id: str  # pseudonymous; see hash_participant
    amount: float
    submitted_at: datetime
    explanation: str | None = None


@dataclass(frozen=True)
class CommunityConfig:
    """Safeguard settings and blend weights. The weights are design choices, not statistically proven values."""

    max_multiple_of_request: float = 3.0
    min_participants: int = 5
    max_submissions_per_participant: int = 3
    burst_window_seconds: int = 600
    burst_min_count: int = 5
    burst_share: float = 0.5
    identical_min_participants: int = 10
    identical_share: float = 0.6
    model_weight: float = 0.70
    community_weight: float = 0.30


@dataclass(frozen=True)
class CommunitySummary:
    """What the community suggested, how many people took part and whether the result can be used."""

    n_submissions: int
    n_valid: int
    n_participants: int
    rejected: dict
    flags: tuple[str, ...]
    median: float | None
    q1: float | None
    q3: float | None
    usable: bool
    message: str


def hash_participant(raw_id: str, salt: str) -> str:
    """Turns a user id into a pseudonymous participant id so suggestions cannot be traced back to a person."""
    return hashlib.sha256(f"{salt}:{raw_id}".encode("utf-8")).hexdigest()[:16]


def validate_suggestion(s: CommunitySuggestion, requested_amount: float, cfg: CommunityConfig | None = None) -> list[str]:
    """Lists the reasons a suggestion cannot be counted (empty list if it is valid)."""
    cfg = cfg or CommunityConfig()
    problems = []
    try:
        amount = finite("amount", s.amount)
    except ValueError:
        return ["amount_not_a_number"]
    if amount <= 0:
        problems.append("amount_not_positive")
    if amount > cfg.max_multiple_of_request * requested_amount:
        problems.append("amount_above_allowed_range")
    if not s.participant_id:
        problems.append("missing_participant")
    return problems


def summarise_community(
    suggestions: Iterable[CommunitySuggestion],
    requested_amount: float,
    cfg: CommunityConfig | None = None,
) -> CommunitySummary:
    """Summarises valid suggestions by their median and checks for repeated or coordinated submissions.

    Invalid amounts are rejected. A participant who submitted more than the
    allowed number of times is excluded; otherwise only their latest
    suggestion counts. The summary is marked unusable when too few people took
    part or when a burst of submissions or a dominant identical amount appears.
    """
    cfg = cfg or CommunityConfig()
    items = list(suggestions)
    rejected: Counter = Counter()
    valid = []
    for s in items:
        problems = validate_suggestion(s, requested_amount, cfg)
        if problems:
            rejected.update(problems)
        else:
            valid.append(s)

    by_person: dict[str, list[CommunitySuggestion]] = defaultdict(list)
    for s in valid:
        by_person[s.participant_id].append(s)
    kept: list[CommunitySuggestion] = []
    for person, entries in by_person.items():
        if len(entries) > cfg.max_submissions_per_participant:
            rejected["too_many_submissions"] += len(entries)
            continue
        kept.append(max(entries, key=lambda e: e.submitted_at))

    flags = []
    n = len(kept)
    if n:
        times = sorted(s.submitted_at.timestamp() for s in kept)
        longest, j = 0, 0
        for k, t in enumerate(times):
            while t - times[j] > cfg.burst_window_seconds:
                j += 1
            longest = max(longest, k - j + 1)
        if longest >= max(cfg.burst_min_count, cfg.burst_share * n):
            flags.append("burst_of_submissions")
        counts = Counter(round(s.amount, 2) for s in kept)
        if n >= cfg.identical_min_participants and max(counts.values()) / n >= cfg.identical_share:
            flags.append("identical_amounts")

    amounts = np.array([s.amount for s in kept], dtype=float)
    median = q1 = q3 = None
    if n:
        median, q1, q3 = (float(x) for x in np.percentile(amounts, [50, 25, 75]))
    usable = n >= cfg.min_participants and not flags
    if n < cfg.min_participants:
        message = f"Only {n} participant(s); at least {cfg.min_participants} are needed before community input is used."
    elif flags:
        message = "Unusual submission pattern detected; community input is shown but not used."
    else:
        message = f"Median of {n} participants' suggestions."
    return CommunitySummary(
        n_submissions=len(items), n_valid=len(valid), n_participants=n, rejected=dict(rejected),
        flags=tuple(flags), median=median, q1=q1, q3=q3, usable=usable, message=message,
    )


def blend_proposal(
    model_loan: float | None,
    summary: CommunitySummary,
    ceiling: float | None,
    cfg: CommunityConfig | None = None,
) -> dict:
    """Blends the model's loan with the community median, never beyond the evidence-supported ceiling.

    L_proposal = model_weight * L_model + community_weight * L_community
    (default 0.70 / 0.30). The community part is ignored when the summary is
    not usable. The result is capped at the ceiling (the optimistic end of the
    evidence-based loan range) and the uncapped value is reported. It is advice
    only: no funds are approved or transferred.
    """
    cfg = cfg or CommunityConfig()
    if abs(cfg.model_weight + cfg.community_weight - 1.0) > 1e-9 or min(cfg.model_weight, cfg.community_weight) < 0:
        raise ValueError("model_weight and community_weight must be non-negative and sum to 1")
    base = {"advisory_only": True, "community_median": summary.median, "community_used": False}
    if model_loan is None:
        return {**base, "proposal": None, "uncapped_proposal": None, "capped": False,
                "weights_applied": None, "note": "No model loan to adjust."}
    if not summary.usable or summary.median is None:
        return {**base, "proposal": float(model_loan), "uncapped_proposal": float(model_loan), "capped": False,
                "weights_applied": (1.0, 0.0), "note": summary.message}
    raw = cfg.model_weight * model_loan + cfg.community_weight * summary.median
    limit = raw if ceiling is None else ceiling
    proposal = min(raw, limit)
    return {**base, "community_used": True, "proposal": float(proposal), "uncapped_proposal": float(raw),
            "capped": raw > limit + 1e-9, "weights_applied": (cfg.model_weight, cfg.community_weight),
            "note": "Capped at the evidence-supported ceiling." if raw > limit + 1e-9 else summary.message}
