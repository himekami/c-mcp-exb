from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from scipy import stats as scipy_stats

from arcgis_exb_mcp.sanitize.response import ResponseSanitizer


def correlation_matrix(df: pd.DataFrame, fields: list[str], sanitizer: ResponseSanitizer) -> dict[str, Any]:
    present = [f for f in fields if f in df.columns]
    if len(present) < 2:
        return {"error": "Need at least two numeric fields present in data."}
    numeric = df[present].apply(pd.to_numeric, errors="coerce").dropna()
    if numeric.empty:
        return {"error": "No numeric rows after coercion."}
    corr = numeric.corr().round(4)
    rows = []
    for a in present:
        for b in present:
            rows.append({"field_a": a, "field_b": b, "correlation": float(corr.loc[a, b])})
    return {"pairs": sanitizer.sanitize_table(rows)}


def run_test(
    test: str,
    df: pd.DataFrame,
    field_a: str,
    field_b: str | None,
    sanitizer: ResponseSanitizer,
) -> dict[str, Any]:
    a = pd.to_numeric(df[field_a], errors="coerce").dropna()
    result: dict[str, Any] = {"test": test, "field_a": field_a}
    if test == "ttest_ind":
        if not field_b:
            return {"error": "field_b required for ttest_ind"}
        b = pd.to_numeric(df[field_b], errors="coerce").dropna()
        if len(a) < 2 or len(b) < 2:
            return {"error": "Insufficient samples."}
        t_stat, p_val = scipy_stats.ttest_ind(a, b, equal_var=False, nan_policy="omit")
        result.update(
            {
                "statistic": float(t_stat),
                "p_value": float(p_val),
                "n_a": int(len(a)),
                "n_b": int(len(b)),
                "field_b": field_b,
            }
        )
    elif test == "chi2":
        if not field_b:
            return {"error": "field_b required for chi2"}
        ct = pd.crosstab(df[field_a], df[field_b])
        chi2, p_val, dof, _ = scipy_stats.chi2_contingency(ct)
        result.update(
            {
                "statistic": float(chi2),
                "p_value": float(p_val),
                "dof": int(dof),
                "field_b": field_b,
            }
        )
    elif test == "describe":
        desc = a.describe()
        rows = [{"metric": k, "value": float(v)} for k, v in desc.items() if np.isfinite(v)]
        result["summary"] = sanitizer.sanitize_table(rows)
    else:
        return {"error": f"Unknown test: {test}"}
    return sanitizer.sanitize(result)