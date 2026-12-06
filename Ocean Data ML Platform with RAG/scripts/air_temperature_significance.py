"""Is the air-temperature RMSE gap over persistence statistically real?

The headline from air_temperature_benchmark.py -- 48% lower RMSE than a naive
persistence baseline at the twelve-hour horizon -- is a point estimate on one
test split. A point estimate cannot say whether the gap would survive a
different split, and at four of the seven horizons the sign is the other way
round, which is exactly the situation where a significance test earns its keep.

This runs a Diebold-Mariano test per horizon on the squared-error loss
differential, with the Harvey-Leybourne-Newbold small-sample correction.

    python -m scripts.air_temperature_significance
    python -m scripts.air_temperature_significance --model univariate

d_t = e_persistence(t)^2 - e_xgboost(t)^2, so a POSITIVE mean favours XGBoost.
h-step-ahead forecast errors are serially correlated by construction, so the
variance uses a Newey-West sum over h-1 lags rather than the raw variance,
which would otherwise overstate significance badly at long horizons.

Reported, never asserted: the test says whether the two forecasts differ in
accuracy, not that one model is better in general.
"""

import argparse
import json
import math
from pathlib import Path

import numpy as np
from xgboost import XGBRegressor

from app.core.settings import settings
from scripts.air_temperature_benchmark import (
    CONTEXT_FEATURES,
    HORIZONS_MINUTES,
    UNIVARIATE_FEATURES,
    XGB_PARAMS,
    load_series,
)

# Newey-West over h-1 lags is the textbook choice, but at h=1440 that is 1439
# lags on ~24k points and the estimate becomes mostly noise. Capping keeps the
# long horizons interpretable; the cap is reported so it is never invisible.
MAX_LAGS = 200


def _normal_sf_two_sided(z):
    """Two-sided p-value from the standard normal, without scipy."""
    return math.erfc(abs(z) / math.sqrt(2.0))


def diebold_mariano(e1, e2, horizon):
    """DM on squared-error loss. Positive statistic favours the SECOND model."""
    d = np.asarray(e1, dtype=float) ** 2 - np.asarray(e2, dtype=float) ** 2
    n = d.size
    if n < 8:
        return None
    d_bar = float(d.mean())
    dev = d - d_bar
    gamma0 = float(dev @ dev) / n
    lags = min(max(horizon - 1, 0), MAX_LAGS, n - 1)
    if gamma0 == 0.0:
        # Every loss differential is identical. If it is also zero the two
        # forecasts are the same series, which is "no difference", not a test
        # that failed. A constant non-zero differential has no sampling
        # variation either, so it is reported rather than given a p-value.
        return {
            "n": n,
            "mean_loss_diff": d_bar,
            "lags": lags,
            "variance_estimate": 0.0,
            "dm_stat": 0.0,
            "dm_stat_hln": 0.0,
            "p_value": 1.0,
            "verdict": (
                "no significant difference"
                if d_bar == 0.0
                else "constant loss difference, no sampling variation"
            ),
        }
    acc = gamma0
    for j in range(1, lags + 1):
        gj = float(dev[j:] @ dev[:-j]) / n
        acc += 2.0 * gj
    if acc <= 0:
        # A non-positive long-run variance estimate means the lag window is too
        # wide for this sample; report it rather than emit a bogus statistic.
        return {
            "n": n,
            "mean_loss_diff": d_bar,
            "lags": lags,
            "variance_estimate": acc,
            "dm_stat": None,
            "p_value": None,
            "verdict": "variance estimate non-positive, test not usable",
        }
    var_d_bar = acc / n
    dm = d_bar / math.sqrt(var_d_bar)
    # Harvey, Leybourne & Newbold (1997) small-sample correction
    h = max(horizon, 1)
    corr = (n + 1 - h + (h * (h - 1) / n)) / n
    hln = dm * math.sqrt(corr) if corr > 0 else dm
    p = _normal_sf_two_sided(hln)
    if p < 0.05:
        verdict = "xgboost better" if d_bar > 0 else "persistence better"
    else:
        verdict = "no significant difference"
    return {
        "n": n,
        "mean_loss_diff": d_bar,
        "lags": lags,
        "variance_estimate": acc,
        "dm_stat": dm,
        "dm_stat_hln": hln,
        "p_value": p,
        "verdict": verdict,
    }


def errors_for_horizon(df, horizon, features):
    target = df["air_temperature"].shift(-horizon)
    valid = target.notna()
    X = df.loc[valid]
    y = target[valid]
    persistence_pred = df.loc[valid, "air_temperature"]

    split = int(len(X) * 0.8)
    X_train, X_test = X.iloc[:split], X.iloc[split:]
    y_train, y_test = y.iloc[:split], y.iloc[split:]
    persist_test = persistence_pred.iloc[split:]

    model = XGBRegressor(**XGB_PARAMS)
    model.fit(X_train[features], y_train)
    preds = model.predict(X_test[features])

    return (np.asarray(y_test) - np.asarray(persist_test), np.asarray(y_test) - np.asarray(preds))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--model",
        choices=["context", "univariate"],
        default="context",
        help="which XGBoost variant to test against persistence",
    )
    ap.add_argument("--out", default="artifacts/reports/air_temperature_significance.json")
    args = ap.parse_args()

    features = CONTEXT_FEATURES if args.model == "context" else UNIVARIATE_FEATURES
    settings.ensure_dirs()
    df = load_series()
    print("Rows: %d, spanning %s to %s" % (len(df), df["time"].min(), df["time"].max()))
    print("Comparing persistence against xgboost_%s\n" % args.model)

    rows = []
    for horizon in HORIZONS_MINUTES:
        e_persist, e_model = errors_for_horizon(df, horizon, features)
        rmse_p = float(np.sqrt(np.mean(e_persist**2)))
        rmse_m = float(np.sqrt(np.mean(e_model**2)))
        stat = diebold_mariano(e_persist, e_model, horizon)
        row = {
            "horizon_minutes": horizon,
            "persistence_rmse": rmse_p,
            "model_rmse": rmse_m,
            "rmse_change_pct": 100.0 * (rmse_p - rmse_m) / rmse_p,
            "max_lags_cap": MAX_LAGS,
            **(stat or {}),
        }
        rows.append(row)
        print(
            "h=%-5d persist=%.4f model=%.4f  %+6.1f%%  DM=%s p=%s  %s"
            % (
                horizon,
                rmse_p,
                rmse_m,
                row["rmse_change_pct"],
                ("%.3f" % stat["dm_stat_hln"])
                if stat and stat.get("dm_stat_hln") is not None
                else "n/a",
                ("%.3g" % stat["p_value"]) if stat and stat.get("p_value") is not None else "n/a",
                stat["verdict"] if stat else "n/a",
            )
        )

    payload = {
        "model": "xgboost_%s" % args.model,
        "loss": "squared error",
        "correction": "Harvey-Leybourne-Newbold",
        "max_lags_cap": MAX_LAGS,
        "horizons": rows,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print("\nwrote %s" % out)


if __name__ == "__main__":
    main()
