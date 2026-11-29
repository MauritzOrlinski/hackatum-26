# NGeo Impact Finance: engine vs. specification

## Verdict
The pasted engine covers the *names* of the spec (E/I/D score, Beta update, DSCR, loan-vs-grant) but only as one-line
formulas. Several behaviours were wrong or contradicted the spec, and Phases 3 (Monte Carlo), 5 (community) and 9 (tests) were missing.
It is now a `waterpoint/funding/` package (spec Phase 6 layout) with a compatibility layer, so old calls keep working.

## Bugs and spec violations found in the original code

| # | Original behaviour | Problem | Now |
|---|---|---|---|
| 1 | `dscr = cfads / (cfads / 1.25)` | Always 1.25, whatever the loan. DSCR carried no information. | DSCR is computed for the *requested* loan on its real schedule (min and average over the years). |
| 2 | `min(max_loan, requested_amount * 2)` | Arbitrary 2x cap; "max affordable loan" depended on the request. | Largest loan that keeps DSCR at the target in every year; no request-based cap. |
| 3 | Annual end-of-year annuity only; existing debt, fees, grace period ignored | Spec: use the actual schedule incl. interest, fees, timing, and existing liabilities. | `LoanTerms` (grace years, upfront and annual fees, custom schedule); existing debt service is subtracted every year. |
| 4 | `cfads <= 0` returned `insufficient_financial_data` with DSCR 0 | Mixed "no data" with "real negative cash flow"; `None` input crashed. | Three distinct states: `insufficient_financial_data` (nothing invented, missing items listed), `no_cash_flow_capacity`, `assessed`. |
| 5 | `impact_based_capacity = project_budget * impact_score` | Spec: do not automatically convert an impact score into a loan; must reflect financing need and evidence. | Capacity = min(budget, financing need) x a *conservative quantile* of the simulated score; thin evidence shrinks it; verdict "no evidence" supports none. |
| 6 | `impact_score < 0.40` gave **a grant for the full request** | Inverted incentive: the weaker the project, the bigger the free money. | Weak impact never triggers a grant; the loan is limited to what the evidence supports. |
| 7 | `grant = requested - loan` when impact >= 0.75 | Grant could exceed what impact evidence justifies. | Grant-type amount only when repayment is the limit and impact is strong, and never above the impact-supported amount. |
| 8 | Missing E/I/D crashed (`None` arithmetic) | Spec: missing data must not be zero performance. | Known dimensions are rescaled; unknown ones widen the 95 % interval (treated as completely unknown), coverage is reported, < 50 % coverage = `insufficient_evidence`. |
| 9 | No evidence verdict | Spec: keep "evidence found / inconclusive / no evidence"; inconclusive is not failure. | Verdict is an input and an output; "inconclusive" makes I *unknown*, not low. |
| 10 | Beta update returned only the mean | No interval, no validation, no pooling, no minimum-evidence rule. | 95 % credible interval, input validation, partial pooling between groups, success probability shown only with 5+ comparable projects. |
| 11 | No uncertainty anywhere downstream | Spec: preserve uncertainty through the recommendation. | Every capacity is a low / central / high range; the recommended loan uses the conservative end and the range is returned. |
| 12 | No simulated-data label, model version or approval status | Spec Phases 7 and 10. | `data_origin` travels with every result ("SIMULATED DATA" banner), `model_version`, `approval_status = "pending_review"`. |

## What was added
- **Criterion A** (`impact_assessment.py`, `bayesian_model.py`): configurable weights (default 0.25/0.50/0.25, documented as provisional), seeded 95 % interval, factor breakdown, data-quality flag, comparable-project count, impact-based capacity range, partial pooling (beta-binomial, method-of-moments prior strength).
- **Criterion B** (`repayment_assessment.py`, `monte_carlo.py`): CFADS derivation (reported / income - costs / history), DSCR, 10,000-scenario stress test (income swings, delayed funding, cost shocks, cash buffer), repayment rate with a sensitivity band, loan capacity at 90 / 75 / 60 % reliability (also capped by the DSCR limit), risk category, risk factors, missing-information list. A *repayment probability* appears only when comparable historical loan data (30+ loans) is supplied; otherwise it is explicitly "a scenario stress test, not a validated probability of default".
- **Phase 4** (`recommendation.py`): `L_recommended = min(requested, impact, repayment)`; instruments: standard loan, partial loan, blended finance, grant, plus alternatives (recoverable grant, loan guarantee, project-level financing); "pending" states instead of rejections when a criterion cannot be assessed; `approve_decision()` only for authorised roles, with override reasons recorded.
- **Phase 5** (`community.py`): median and quartiles, amount range check, per-participant limit (latest counts, spammers excluded), burst and identical-amount detection, minimum participants, pseudonymous ids, configurable 70/30 blend. There is no approve function in this module.
- **`engine.py`**: the original three classes and method names, backed by the new logic.
- **Tests** (`test_funding.py`, 38 tests): all the scenarios listed in spec Phase 9 that apply to the core (Bayesian, missing data, Monte Carlo, DSCR, affordability, insufficient data, extremes, community median, manipulation, final recommendation, uncertainty).

## Where I deviated from the spec, and why
1. **Community blend vs. "never exceed what either criterion justifies".** The spec's example (model 70,000, community 90,000, weights 0.7/0.3) gives 76,000, which is above the model's own cap. I resolved the conflict by capping the blended proposal at the optimistic end of the evidence-based loan range, and reporting both the capped and uncapped values. Change `ceiling` in `blend_proposal` if you prefer a stricter cap (for example the recommended loan itself).
2. **Hierarchical model for continuous impact measures** (spec Phase 2, "consider") is not built. Partial pooling is implemented for the binary success rate only.
3. **Success probability appears only with 5+ comparable projects** (`min_comparable_projects`); below that you get a note, not a number.

## Not done yet (needs your repository)
- **Phase 1 and 7-8:** I have not seen `impact.py`, the DuckDB schema, the API conventions or the frontend, so there are no database tables, FastAPI routes or React views yet. The package returns plain dataclasses; `as_dict()` makes them JSON-ready, which is what the routes would return.
- Adapters from existing NGeo data (IATI, WPdx, `impact.py` estimates) to `ImpactInputs` are not written. How E, I and D are derived from NGeo data is a modelling decision still open.
- Authentication, rate limits per request, and storage of financial documents belong to the API/database layer.
- Not validated against real repayment data (none exists). All stress-test assumptions are stated in `SimulationConfig` and returned with every result.

## Run
```bash
cd backend && uv run pytest tests/test_funding.py -q
```
In this environment pytest was not installed, so I ran the tests with a small stand-in runner: all passed. Please run them with real pytest before merging.
