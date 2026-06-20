from __future__ import annotations

import shutil
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.outliers_influence import variance_inflation_factor


OUTCOME_LABELS = {
    "total": "Total waste",
    "litter": "Litter",
    "garbage_bag": "Garbage bag",
    "cardboard": "Cardboard",
    "bulk_waste": "Bulky waste",
    "other": "Other",
}

SURFACE_PREDICTORS = {
    "green_share": "Green share",
    "water_share": "Water share",
    "building_share": "Building share",
    "road_all_length_m_per_km2": "Road length density",
}

FUNCTION_INDICATOR_PREDICTORS = {
    "poi_food_drink_nightlife_density_per_km2": "Food / Drink POI density",
    "poi_retail_density_per_km2": "Retail POI density",
    "poi_culture_tourism_density_per_km2": "Culture / Tourism POI density",
    "poi_lodging_density_per_km2": "Lodging POI density",
    "poi_green_leisure_density_per_km2": "Green / Leisure POI density",
    "poi_public_service_density_per_km2": "Public-service POI density",
    "bag_vbo_density_woonfunctie_per_km2": "BAG residential density",
}

POI_COUNT_PREDICTORS = {
    "detail_poi_count_food_drink_nightlife": "Food / Drink / Nightlife POI count",
    "detail_poi_count_retail": "Retail POI count",
    "detail_poi_count_culture_tourism": "Culture / Tourism POI count",
    "detail_poi_count_lodging": "Lodging POI count",
    "detail_poi_count_green_leisure": "Green / Leisure POI count",
    "poi_count_public_service": "Public service POI count",
}

PREDICTOR_GROUPS = {
    "surface": SURFACE_PREDICTORS,
    "function_indicator": FUNCTION_INDICATOR_PREDICTORS,
    "poi_count": POI_COUNT_PREDICTORS,
}

MODEL_PREDICTORS = {
    "green_share": ("green_z", "surface"),
    "water_share": ("water_z", "surface"),
    "building_share": ("building_z", "surface"),
    "road_all_length_m_per_km2": ("road_density_z", "surface"),
    "poi_food_drink_nightlife_density_per_km2": ("poi_food_drink_nightlife_density_z", "function_indicator"),
    "poi_retail_density_per_km2": ("poi_retail_density_z", "function_indicator"),
    "poi_culture_tourism_density_per_km2": ("poi_culture_tourism_density_z", "function_indicator"),
    "poi_lodging_density_per_km2": ("poi_lodging_density_z", "function_indicator"),
    "poi_green_leisure_density_per_km2": ("poi_green_leisure_density_z", "function_indicator"),
    "poi_public_service_density_per_km2": ("poi_public_service_density_z", "function_indicator"),
    "bag_vbo_density_woonfunctie_per_km2": ("bag_woonfunctie_density_z", "function_indicator"),
}

MODEL_SPECS = {
    "intercept_only": ("Intercept only", []),
    "surface_only": ("Surface only", list(SURFACE_PREDICTORS)),
    "function_indicators_only": ("Function indicators only", list(FUNCTION_INDICATOR_PREDICTORS)),
    "surface_plus_function_indicators": (
        "Surface + function indicators",
        [*SURFACE_PREDICTORS, *FUNCTION_INDICATOR_PREDICTORS],
    ),
}


def _outcome_column(outcome_slug: str, metric: str) -> str:
    suffix = "presence" if metric == "presence" else "rate"
    return f"{outcome_slug}_{suffix}"


def _bh_q_values(p_values: Iterable[float]) -> np.ndarray:
    values = np.asarray(list(p_values), dtype=float)
    ok = np.isfinite(values)
    q = np.full(values.shape, np.nan, dtype=float)
    if ok.any():
        q[ok] = multipletests(values[ok], method="fdr_bh")[1]
    return q


def _predictor_label(predictor: str) -> str:
    for group in (SURFACE_PREDICTORS, FUNCTION_INDICATOR_PREDICTORS, POI_COUNT_PREDICTORS):
        if predictor in group:
            return group[predictor]
    return predictor


def _outcome_count_column(frame: pd.DataFrame, outcome_slug: str, metric: str) -> pd.Series | None:
    if metric == "presence":
        image_count_col = f"{outcome_slug}_presence_image_count"
        if image_count_col in frame.columns:
            return pd.to_numeric(frame[image_count_col], errors="coerce")
        rate_col = f"{outcome_slug}_presence"
        if rate_col in frame.columns and "image_count" in frame.columns:
            return (pd.to_numeric(frame[rate_col], errors="coerce") * pd.to_numeric(frame["image_count"], errors="coerce")).round()
        return None
    count_col = f"{outcome_slug}_count"
    if count_col in frame.columns:
        return pd.to_numeric(frame[count_col], errors="coerce")
    return None


def _model_frame(frame: pd.DataFrame, outcome_slug: str, metric: str, predictors: list[str]) -> pd.DataFrame | None:
    if "image_count" not in frame.columns:
        raise ValueError("analysis_frame.csv must contain image_count for offset-based NB models.")
    y = _outcome_count_column(frame, outcome_slug, metric)
    if y is None:
        return None
    needed = ["image_count", *[MODEL_PREDICTORS[predictor][0] for predictor in predictors]]
    missing = [col for col in needed if col not in frame.columns]
    if missing:
        return None
    data = frame[needed].copy()
    data["__y__"] = y
    if "excluded_low_sample" in frame.columns:
        excluded = frame["excluded_low_sample"].astype(str).str.lower().isin({"1", "true", "yes"})
        data = data.loc[~excluded].copy()
    data = data.apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
    data = data.loc[(data["image_count"] > 0) & (data["__y__"] >= 0)]
    if data.empty:
        return None
    return data


def _fit_negative_binomial(data: pd.DataFrame, predictors: list[str]):
    import statsmodels.api as sm

    x_cols = [MODEL_PREDICTORS[predictor][0] for predictor in predictors]
    if x_cols:
        x = data[x_cols].copy()
    else:
        x = pd.DataFrame(index=data.index)
    x = sm.add_constant(x, has_constant="add")
    y = data["__y__"].astype(float)
    offset = np.log(data["image_count"].astype(float).clip(lower=1))
    model = sm.NegativeBinomial(y, x, offset=offset)
    return model.fit(disp=0, maxiter=200)


def _pseudo_r2_values(result, null_llf: float, nobs: int) -> dict[str, float]:
    llf = float(getattr(result, "llf", np.nan))
    if not np.isfinite(llf) or not np.isfinite(null_llf) or nobs <= 0:
        return {"mcfadden_r2": np.nan, "cox_snell_r2": np.nan, "nagelkerke_r2": np.nan}
    mcfadden = 1.0 - (llf / null_llf) if null_llf else np.nan
    cox_snell = 1.0 - np.exp((2.0 / nobs) * (null_llf - llf))
    max_cox = 1.0 - np.exp((2.0 / nobs) * null_llf)
    nagelkerke = cox_snell / max_cox if max_cox else np.nan
    return {"mcfadden_r2": float(mcfadden), "cox_snell_r2": float(cox_snell), "nagelkerke_r2": float(nagelkerke)}


def _conf_value(conf, term: str, idx: int) -> float:
    try:
        return float(conf.loc[term].iloc[idx])
    except Exception:
        return np.nan


def compute_nb_models(frame: pd.DataFrame, *, metric: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    fit_rows: list[dict[str, object]] = []
    coef_rows: list[dict[str, object]] = []

    for outcome_slug, outcome_label in OUTCOME_LABELS.items():
        null_data = _model_frame(frame, outcome_slug, metric, [])
        null_llf = np.nan
        if null_data is not None:
            try:
                null_result = _fit_negative_binomial(null_data, [])
                null_llf = float(null_result.llf)
            except Exception:
                null_llf = np.nan

        for model_name, (model_label, predictors) in MODEL_SPECS.items():
            data = _model_frame(frame, outcome_slug, metric, predictors)
            row = {
                "outcome_slug": outcome_slug,
                "outcome_label": outcome_label,
                "model_name": model_name,
                "model_label": model_label,
                "nobs": int(len(data)) if data is not None else 0,
                "log_likelihood": np.nan,
                "aic": np.nan,
                "alpha": np.nan,
                "converged": False,
                "error_message": "",
            }
            if data is None:
                row["error_message"] = "Missing required outcome, offset, or predictor columns."
                fit_rows.append(row)
                continue
            try:
                result = _fit_negative_binomial(data, predictors)
                row.update(
                    {
                        "log_likelihood": float(result.llf),
                        "aic": float(result.aic),
                        "alpha": float(result.params.get("alpha", np.nan)),
                        "converged": bool(result.mle_retvals.get("converged", True)) if hasattr(result, "mle_retvals") else True,
                    }
                )
                if metric == "presence":
                    row.update(_pseudo_r2_values(result, null_llf, int(len(data))))
                if predictors:
                    conf = result.conf_int()
                    for predictor in predictors:
                        term = MODEL_PREDICTORS[predictor][0]
                        coef = float(result.params.get(term, np.nan))
                        coef_rows.append(
                            {
                                "outcome_slug": outcome_slug,
                                "outcome_label": outcome_label,
                                "model_name": model_name,
                                "predictor": predictor,
                                "predictor_label": _predictor_label(predictor),
                                "predictor_group": MODEL_PREDICTORS[predictor][1],
                                "coef": coef,
                                "irr": float(np.exp(coef)) if np.isfinite(coef) else np.nan,
                                "irr_ci_low": float(np.exp(_conf_value(conf, term, 0))),
                                "irr_ci_high": float(np.exp(_conf_value(conf, term, 1))),
                                "p_value": float(result.pvalues.get(term, np.nan)),
                            }
                        )
            except Exception as exc:
                row["error_message"] = f"{type(exc).__name__}: {exc}"
            fit_rows.append(row)

    coef = pd.DataFrame(coef_rows)
    if not coef.empty:
        coef["q_value_bh"] = np.nan
        for model_name, idx in coef.groupby("model_name").groups.items():
            coef.loc[idx, "q_value_bh"] = _bh_q_values(coef.loc[idx, "p_value"])
    fit = pd.DataFrame(fit_rows)
    return fit, coef


def compute_predictor_vif(frame: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for model_name, (model_label, predictors) in MODEL_SPECS.items():
        if not predictors:
            continue
        z_cols = [MODEL_PREDICTORS[predictor][0] for predictor in predictors]
        if any(col not in frame.columns for col in z_cols):
            continue
        data = frame[z_cols].apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
        if len(data) < len(z_cols) + 2:
            continue
        values = data.to_numpy(dtype=float)
        for idx, predictor in enumerate(predictors):
            rows.append(
                {
                    "model_name": model_name,
                    "model_label": model_label,
                    "predictor": predictor,
                    "predictor_label": _predictor_label(predictor),
                    "predictor_group": MODEL_PREDICTORS[predictor][1],
                    "vif": float(variance_inflation_factor(values, idx)),
                }
            )
    return pd.DataFrame(rows)


def compute_spearman_summary(
    frame: pd.DataFrame,
    *,
    metric: str,
    predictor_group: str,
) -> pd.DataFrame:
    if predictor_group not in PREDICTOR_GROUPS:
        raise ValueError(f"Unsupported predictor group: {predictor_group}")
    predictors = PREDICTOR_GROUPS[predictor_group]
    rows: list[dict[str, object]] = []
    for outcome_slug, outcome_label in OUTCOME_LABELS.items():
        outcome_col = _outcome_column(outcome_slug, metric)
        if outcome_col not in frame.columns:
            continue
        for predictor, predictor_label in predictors.items():
            if predictor not in frame.columns:
                continue
            data = frame[[outcome_col, predictor]].apply(pd.to_numeric, errors="coerce").dropna()
            if len(data) < 3 or data[outcome_col].nunique() < 2 or data[predictor].nunique() < 2:
                rho = np.nan
                p_value = np.nan
            else:
                rho, p_value = spearmanr(data[outcome_col], data[predictor])
            rows.append(
                {
                    "outcome_slug": outcome_slug,
                    "outcome_label": outcome_label,
                    "predictor": predictor,
                    "predictor_label": predictor_label,
                    "predictor_group": predictor_group,
                    "spearman_rho": float(rho) if np.isfinite(rho) else np.nan,
                    "p_value": float(p_value) if np.isfinite(p_value) else np.nan,
                    "n": int(len(data)),
                }
            )
    out = pd.DataFrame(rows)
    if not out.empty:
        out["q_value_bh"] = _bh_q_values(out["p_value"])
    return out


def _write_recomputed_summary(output_dir: Path, metric: str, frames: dict[str, pd.DataFrame]) -> None:
    lines = [
        f"# Recomputed 100 m Association Summary ({metric})",
        "",
        "This file is generated by the standalone reproducibility package from the packaged `analysis_frame.csv`.",
        "It recomputes the Spearman association tables, VIF diagnostics, and non-spatial negative-binomial models.",
        "Packaged manuscript heatmaps and summary files are copied for provenance where available.",
        "",
    ]
    for group, frame in frames.items():
        if frame.empty:
            continue
        strongest = (
            frame.dropna(subset=["spearman_rho"])
            .assign(abs_rho=lambda df: df["spearman_rho"].abs())
            .sort_values(["outcome_slug", "abs_rho"], ascending=[True, False])
            .groupby("outcome_slug", as_index=False)
            .head(1)
        )
        lines.append(f"## Strongest Spearman Associations: {group}")
        lines.append("")
        for row in strongest.itertuples(index=False):
            lines.append(
                f"- {row.outcome_label}: {row.predictor_label} "
                f"(rho={row.spearman_rho:.3f}, q={row.q_value_bh:.3g}, n={row.n})"
            )
        lines.append("")
    (output_dir / "recomputed_association_summary.md").write_text("\n".join(lines), encoding="utf-8")


def run_packaged_association(
    *,
    provided_dir: Path,
    output_dir: Path,
    outcome: str,
) -> None:
    metric = "presence" if outcome == "presence" else "rate"
    source_dir = provided_dir / f"spatial/waste_environment_{outcome}_100m"
    if not source_dir.exists():
        raise FileNotFoundError(f"Provided association directory not found: {source_dir}")
    frame_path = source_dir / "analysis_frame.csv"
    if not frame_path.exists():
        raise FileNotFoundError(f"Packaged analysis frame not found: {frame_path}")

    output_dir.mkdir(parents=True, exist_ok=True)
    frame = pd.read_csv(frame_path)
    frame.to_csv(output_dir / "analysis_frame.csv", index=False)

    groups = ["surface", "function_indicator"]
    if outcome == "count":
        groups.append("poi_count")

    summaries: dict[str, pd.DataFrame] = {}
    for group in groups:
        summary = compute_spearman_summary(frame, metric=metric, predictor_group=group)
        summaries[group] = summary
        summary.to_csv(output_dir / f"{group}_spearman_summary.csv", index=False)

    model_fit, nb_coef = compute_nb_models(frame, metric=metric)
    model_fit.to_csv(output_dir / "model_fit_summary.csv", index=False)
    nb_coef.to_csv(output_dir / "nb_model_coefficients.csv", index=False)
    vif = compute_predictor_vif(frame)
    vif.to_csv(output_dir / "predictor_vif.csv", index=False)

    for pattern in (
        "*.png",
        "environment_association_summary.md",
        "bag_residential_grid_summary.csv",
        "analysis_frame.gpkg",
        "spatial_*.csv",
        "spatial_*.md",
    ):
        for source in source_dir.glob(pattern):
            target = output_dir / source.name
            if source.resolve() != target.resolve():
                shutil.copy2(source, target)

    _write_recomputed_summary(output_dir, metric, summaries)
