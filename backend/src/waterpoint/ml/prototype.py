"""Run with python -m waterpoint.ml.prototype --output data/ml-prototype.

Uses observation years, not historical release vintages: this is a retrospective
benchmark, not a simulation of information available to a forecaster at the time.
"""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

INDICATORS = ("basic_sanitation", "clean_cooking", "under_five_mortality", "literacy")
DATA = Path(__file__).resolve().parents[1] / "data"


def load_panel(directory=DATA):
    snapshots = {key: json.loads((directory / f"{key}.json").read_text()) for key in INDICATORS}
    series = {
        key: {
            country: {int(p["year"]): float(p["value"]) for p in points if p["value"] is not None}
            for country, points in snapshot["countries"].items()
        }
        for key, snapshot in snapshots.items()
    }
    countries = sorted({c for s in series.values() for c in s})
    years = sorted({y for s in series.values() for points in s.values() for y in points})
    rows = []
    for country in countries:
        for year in range(max(2000, min(years)), max(years)):
            row = {"country": country, "year": year}
            for key in INDICATORS:
                points = series[key].get(country, {})
                past = [y for y in points if y <= year]
                latest = max(past) if past else None
                age = year - latest if latest is not None else np.nan
                row[key] = points[latest] if latest is not None and age <= 5 else np.nan
                row[key + "_age"] = age
                row[key + "_trend"] = (
                    points[year] - points[year - 1] if year in points and year - 1 in points else np.nan
                )
                # Targets require actual consecutive observations; never interpolate labels.
                row[key + "_next"] = points.get(year + 1, np.nan) if year in points else np.nan
            rows.append(row)
    return pd.DataFrame(rows), snapshots


def split_panel(panel, target, cutoff=2020):
    countries = sorted(
        panel.country.unique(), key=lambda c: hashlib.sha256(("ngeo42" + c).encode()).hexdigest()
    )
    held = set(countries[: max(1, len(countries) // 5)])
    eligible = panel[target + "_next"].notna() & panel[target].notna()
    train = panel[eligible & ~panel.country.isin(held) & (panel.year + 1 <= cutoff)].copy()
    test = panel[eligible & panel.country.isin(held) & (panel.year + 1 > cutoff)].copy()
    return train, test, sorted(held)


def run(output, cutoff=2020):
    import matplotlib
    from catboost import CatBoostRegressor, Pool

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    output.mkdir(parents=True, exist_ok=True)
    panel, snapshots = load_panel()
    features = ["year"] + [f for key in INDICATORS for f in (key, key + "_age", key + "_trend")]
    report = {
        "scope": "National country-year retrospective benchmark; no district or NGO attribution",
        "split": f"Training outcome years <= {cutoff}; test outcome years > {cutoff} in unseen countries",
        "limitations": [
            "Historical publication vintages are unavailable; revised estimates may contain hindsight.",
            "Missing inputs remain missing; past observations expire after five years.",
            "National estimates may be smoothed; accuracy is not evidence of intervention impact.",
            "Wealth has only one district snapshot; satellite and healthcare series are absent locally.",
            "SHAP explains model predictions, not causal effects. No calibrated prediction intervals are provided.",
            "Small held-country sample and correlated yearly observations limit generalization.",
        ],
        "sources": {k: {"url": s["source"], "snapshot_updated": s["updated"]} for k, s in snapshots.items()},
        "models": {},
    }
    predictions = []
    fig, axes = plt.subplots(2, 2, figsize=(13, 9), layout="constrained")
    for target, ax in zip(INDICATORS, axes.flat):
        train, test, held = split_panel(panel, target, cutoff)
        info = {
            "train_rows": len(train),
            "test_rows": len(test),
            "held_out_countries": held,
            "test_countries_with_labels": sorted(test.country.unique()),
            "unit": "deaths per 1,000 live births"
            if target == "under_five_mortality"
            else "percentage points",
        }
        report["models"][target] = info
        ax.set_title(target.replace("_", " ").title())
        if len(train) < 100 or len(test) < 10:
            info["status"] = "insufficient consecutive observations"
            ax.text(0.5, 0.5, info["status"], ha="center", transform=ax.transAxes)
            ax.set_axis_off()
            continue
        # Model the change, preserving a strong persistence baseline.
        model = CatBoostRegressor(
            iterations=250,
            depth=4,
            learning_rate=0.04,
            loss_function="RMSE",
            random_seed=42,
            thread_count=2,
            verbose=False,
            allow_writing_files=False,
        )
        model.fit(train[features], train[target + "_next"] - train[target])
        delta = model.predict(test[features])
        pred = test[target].to_numpy() + delta
        actual = test[target + "_next"].to_numpy()
        persistence = test[target].to_numpy()
        trend = persistence + test[target + "_trend"].fillna(0).to_numpy()

        def mae(values, observed=actual):
            return float(np.mean(np.abs(observed - values)))

        info.update(
            status="evaluated",
            model_mae=mae(pred),
            persistence_mae=mae(persistence),
            trend_mae=mae(trend),
            model_rmse=float(np.sqrt(np.mean((actual - pred) ** 2))),
        )
        info["beats_best_baseline"] = info["model_mae"] < min(info["persistence_mae"], info["trend_mae"])
        values = model.get_feature_importance(Pool(test[features]), type="ShapValues")
        assert np.allclose(values.sum(axis=1), delta), "SHAP contributions must reconstruct predicted change"
        importance = np.mean(np.abs(values[:, :-1]), axis=0)
        info["mean_absolute_shap"] = dict(sorted(zip(features, map(float, importance)), key=lambda p: -p[1]))
        model.save_model(str(output / f"{target}.cbm"))
        pd.DataFrame(values, columns=features + ["expected_change"]).assign(
            country=test.country.to_numpy(), outcome_year=test.year.to_numpy() + 1
        ).to_csv(output / f"{target}-shap.csv", index=False)
        for i, (_, row) in enumerate(test.iterrows()):
            predictions.append(
                {
                    "target": target,
                    "country": row.country,
                    "outcome_year": int(row.year) + 1,
                    "actual": actual[i],
                    "predicted": pred[i],
                    "persistence": persistence[i],
                    "trend": trend[i],
                    "absolute_error": abs(actual[i] - pred[i]),
                }
            )
        best = sorted(zip(features, importance), key=lambda p: p[1])[-7:]
        ax.barh([k for k, _ in best], [v for _, v in best], color="#12827d")
        ax.set_xlabel("Mean |SHAP contribution| to predicted annual change")
    fig.suptitle(
        "NGeo · Indicator prediction prototype\nHeld-out countries and future years · prediction, not NGO impact",
        fontsize=16,
    )
    fig.savefig(output / "explanations.png", dpi=160)
    plt.close(fig)
    pd.DataFrame(predictions).to_csv(output / "predictions.csv", index=False)
    (output / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    lines = [report["scope"], report["split"], ""]
    for target, info in report["models"].items():
        lines.append(f"{target}: {info['status']}; train={info['train_rows']}, test={info['test_rows']}")
        if info["status"] == "evaluated":
            lines.append(
                f"  MAE: CatBoost {info['model_mae']:.3f} | persistence {info['persistence_mae']:.3f} | trend {info['trend_mae']:.3f} ({info['unit']})"
            )
            lines.append(f"  Beats both baselines: {info['beats_best_baseline']}")
    lines += ["", *report["limitations"]]
    (output / "report.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("data/ml-prototype"))
    parser.add_argument("--cutoff", type=int, default=2020)
    args = parser.parse_args()
    run(args.output, args.cutoff)
