"""Statistics that respect how trades cluster: the trading day is the unit."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats as st


def summary(t: pd.DataFrame) -> dict:
    """Expectancy per trade with a t-statistic clustered by day."""
    n = len(t)
    if n < 30:
        return {"n": n, "mean_r": np.nan, "t": np.nan, "p": np.nan, "pf": np.nan,
                "win": np.nan, "cost_r": np.nan, "gross_r": np.nan, "lo": np.nan, "hi": np.nan}
    r = t["r"].to_numpy()
    mean = r.mean()
    e = pd.Series(r - mean).groupby(t["day"].to_numpy()).sum().to_numpy()
    g = len(e)
    se = np.sqrt((e ** 2).sum() * g / max(g - 1, 1)) / n
    z = mean / se if se > 0 else np.nan
    gain, loss = r[r > 0].sum(), -r[r < 0].sum()
    return {"n": n, "mean_r": mean, "t": z, "p": st.norm.sf(z),
            "pf": gain / loss if loss else np.inf, "win": (r > 0).mean(),
            "cost_r": t["cost_r"].mean(), "gross_r": mean + t["cost_r"].mean(),
            "lo": mean - 1.96 * se, "hi": mean + 1.96 * se}


def paired(a: pd.DataFrame, b: pd.DataFrame) -> dict:
    """Mean difference b - a over the same entries, clustered by day."""
    j = a[["r", "day"]].join(b["r"].rename("rb"), how="inner")
    return summary(pd.DataFrame({"r": j.rb - j.r, "day": j.day, "cost_r": 0.0}))


def benjamini_hochberg(p: np.ndarray, q: float = 0.05) -> np.ndarray:
    """Which one-sided p-values survive a false discovery rate of q."""
    p = np.where(np.isnan(p), 1.0, p)
    order = np.argsort(p)
    ok = p[order] <= q * np.arange(1, len(p) + 1) / len(p)
    keep = np.zeros(len(p), bool)
    if ok.any():
        keep[order[: np.nonzero(ok)[0].max() + 1]] = True
    return keep
