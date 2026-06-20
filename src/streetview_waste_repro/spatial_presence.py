from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import numpy as np
import pandas as pd
from statsmodels.stats.multitest import multipletests

from .association import FUNCTION_INDICATOR_PREDICTORS, OUTCOME_LABELS, SURFACE_PREDICTORS


SURFACE_Z = {
    "green_share": "green_z",
    "water_share": "water_z",
    "building_share": "building_z",
    "road_all_length_m_per_km2": "road_density_z",
}

FUNCTION_Z = {
    "poi_food_drink_nightlife_density_per_km2": "poi_food_drink_nightlife_density_z",
    "poi_retail_density_per_km2": "poi_retail_density_z",
    "poi_culture_tourism_density_per_km2": "poi_culture_tourism_density_z",
    "poi_lodging_density_per_km2": "poi_lodging_density_z",
    "poi_green_leisure_density_per_km2": "poi_green_leisure_density_z",
    "poi_public_service_density_per_km2": "poi_public_service_density_z",
    "bag_vbo_density_woonfunctie_per_km2": "bag_woonfunctie_density_z",
}

TERM_LABELS = {
    **{SURFACE_Z[key]: label for key, label in SURFACE_PREDICTORS.items()},
    **{FUNCTION_Z[key]: label for key, label in FUNCTION_INDICATOR_PREDICTORS.items()},
}


@dataclass(frozen=True)
class SpatialModelSpec:
    name: str
    label: str
    base_terms: tuple[str, ...]
    use_spatial_filters: bool


MODEL_SPECS = (
    SpatialModelSpec("intercept_only", "Intercept only", (), False),
    SpatialModelSpec(
        "surface_plus_function",
        "Surface + function indicators",
        tuple([*SURFACE_Z.values(), *FUNCTION_Z.values()]),
        False,
    ),
    SpatialModelSpec("spatial_only", "Spatial filters only", (), True),
    SpatialModelSpec(
        "surface_plus_function_plus_spatial",
        "Surface + function indicators + spatial filters",
        tuple([*SURFACE_Z.values(), *FUNCTION_Z.values()]),
        True,
    ),
)


def _bh(values: pd.Series) -> pd.Series:
    arr = pd.to_numeric(values, errors="coerce").to_numpy(dtype=float)
    ok = np.isfinite(arr)
    out = np.full(arr.shape, np.nan, dtype=float)
    if ok.any():
        out[ok] = multipletests(arr[ok], method="fdr_bh")[1]
    return pd.Series(out, index=values.index)


def _fit_nb_model(frame: pd.DataFrame, *, count_col: str, terms: Sequence[str]):
    import statsmodels.formula.api as smf

    formula_rhs = " + ".join(terms) if terms else "1"
    return smf.negativebinomial(
        f"{count_col} ~ {formula_rhs}",
        data=frame,
        exposure=frame["image_count"],
    ).fit(disp=False, maxiter=500)


def _queen_weights(gdf):
    from libpysal.weights import Queen

    weights = Queen.from_dataframe(gdf, ids=gdf["cell_id"].astype(str).tolist())
    weights.transform = "r"
    return weights


def _moran_from_result(result, weights) -> tuple[float, float]:
    from esda.moran import Moran

    residual = np.asarray(getattr(result, "resid_pearson", np.zeros(int(result.nobs))), dtype=float)
    moran = Moran(residual, weights, two_tailed=False)
    return float(moran.I), float(moran.p_sim)


def _spatial_operator_matrix(weights) -> np.ndarray:
    weights.transform = "b"
    matrix = np.asarray(weights.full()[0], dtype=float)
    matrix = 0.5 * (matrix + matrix.T)
    n = matrix.shape[0]
    centering = np.eye(n, dtype=float) - np.full((n, n), 1.0 / float(n), dtype=float)
    return centering @ matrix @ centering


def _candidate_spatial_filters(gdf, *, max_candidates: int, min_eigenvalue: float = 1e-8) -> tuple[pd.DataFrame, pd.DataFrame]:
    weights = _queen_weights(gdf)
    operator = _spatial_operator_matrix(weights)
    eigenvalues, eigenvectors = np.linalg.eigh(operator)
    order = np.argsort(eigenvalues)[::-1]
    eigenvalues = eigenvalues[order]
    eigenvectors = eigenvectors[:, order]
    positive = eigenvalues > float(min_eigenvalue)
    eigenvalues = eigenvalues[positive]
    eigenvectors = eigenvectors[:, positive]
    if eigenvectors.size == 0:
        raise ValueError("No positive Moran eigenvectors were found for the 100 m grid.")
    keep = min(int(max_candidates), int(eigenvectors.shape[1]))
    data: dict[str, np.ndarray] = {}
    cols: list[str] = []
    for idx in range(keep):
        col = f"spatial_filter_{idx + 1:02d}"
        values = np.asarray(eigenvectors[:, idx], dtype=float)
        std = float(values.std(ddof=0))
        if std > 0:
            values = (values - float(values.mean())) / std
        data[col] = values
        cols.append(col)
    return pd.DataFrame(data, index=gdf.index), pd.DataFrame({"filter_col": cols, "eigenvalue": eigenvalues[:keep]})


def _forward_select_filters(
    frame: pd.DataFrame,
    *,
    count_col: str,
    base_terms: Sequence[str],
    candidate_cols: Sequence[str],
    max_filters: int,
    max_search_per_step: int,
    min_delta_aic: float,
):
    selected: list[str] = []
    current_result = _fit_nb_model(frame, count_col=count_col, terms=base_terms)
    current_aic = float(current_result.aic)
    while len(selected) < int(max_filters):
        residual = np.asarray(current_result.resid_pearson, dtype=float)
        ranked: list[tuple[str, float]] = []
        for col in candidate_cols:
            if col in selected:
                continue
            values = pd.to_numeric(frame[col], errors="coerce").to_numpy(dtype=float)
            corr = np.corrcoef(values, residual)[0, 1]
            ranked.append((col, abs(float(corr)) if np.isfinite(corr) else 0.0))
        ranked.sort(key=lambda item: item[1], reverse=True)
        shortlist = [col for col, _score in ranked[: max(1, int(max_search_per_step))]]
        best_result = None
        best_col = ""
        best_aic = current_aic
        for col in shortlist:
            try:
                candidate = _fit_nb_model(frame, count_col=count_col, terms=[*base_terms, *selected, col])
            except Exception:
                continue
            if float(candidate.aic) < best_aic - float(min_delta_aic):
                best_result = candidate
                best_col = col
                best_aic = float(candidate.aic)
        if best_result is None:
            break
        selected.append(best_col)
        current_result = best_result
        current_aic = best_aic
    return selected, current_result


def _coefficient_rows(result, *, outcome_slug: str, outcome_label: str, model_name: str, filter_cols: Sequence[str]) -> list[dict[str, object]]:
    conf = result.conf_int()
    rows: list[dict[str, object]] = []
    for term, coef in result.params.items():
        if term in {"Intercept", "alpha"}:
            continue
        lo = float(conf.loc[term, 0])
        hi = float(conf.loc[term, 1])
        rows.append(
            {
                "outcome_slug": outcome_slug,
                "outcome_label": outcome_label,
                "model_name": model_name,
                "term": str(term),
                "term_label": term.replace("_", " ") if term in filter_cols else TERM_LABELS.get(term, term),
                "term_group": "spatial_filter" if term in filter_cols else "covariate",
                "coef": float(coef),
                "coef_ci_low": lo,
                "coef_ci_high": hi,
                "irr": float(np.exp(coef)),
                "irr_ci_low": float(np.exp(lo)),
                "irr_ci_high": float(np.exp(hi)),
                "p_value": float(result.pvalues[term]),
            }
        )
    return rows


def _pseudo_r2(row: pd.Series, null_llf: float) -> dict[str, float]:
    llf = float(row.get("log_likelihood", np.nan))
    nobs = int(row.get("nobs", 0))
    if not np.isfinite(llf) or not np.isfinite(null_llf) or nobs <= 0:
        return {"mcfadden_r2": np.nan, "cox_snell_r2": np.nan, "nagelkerke_r2": np.nan}
    cox = 1.0 - np.exp((2.0 / nobs) * (null_llf - llf))
    max_cox = 1.0 - np.exp((2.0 / nobs) * null_llf)
    return {
        "mcfadden_r2": float(1.0 - (llf / null_llf)) if null_llf else np.nan,
        "cox_snell_r2": float(cox),
        "nagelkerke_r2": float(cox / max_cox) if max_cox else np.nan,
    }


def _analysis_frame(analysis_csv: Path, grid_gpkg: Path):
    import geopandas as gpd

    frame = pd.read_csv(analysis_csv)
    excluded = (
        frame["excluded_low_sample"].astype(str).str.lower().isin({"true", "1", "yes"})
        if "excluded_low_sample" in frame.columns
        else pd.Series(False, index=frame.index)
    )
    frame = frame.loc[pd.to_numeric(frame["image_count"], errors="coerce").fillna(0).gt(0) & ~excluded].copy()
    for col in ["image_count", *SURFACE_Z.values(), *FUNCTION_Z.values()]:
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    for outcome in OUTCOME_LABELS:
        count_col = f"{outcome}_presence_image_count"
        if count_col not in frame.columns:
            frame[count_col] = (
                pd.to_numeric(frame[f"{outcome}_presence"], errors="coerce")
                * pd.to_numeric(frame["image_count"], errors="coerce")
            ).round()
        frame[count_col] = pd.to_numeric(frame[count_col], errors="coerce").fillna(0)
    required = ["cell_id", "image_count", *SURFACE_Z.values(), *FUNCTION_Z.values()]
    frame = frame.dropna(subset=required).reset_index(drop=True)
    grid = gpd.read_file(grid_gpkg)
    gdf = grid[["cell_id", "geometry"]].merge(frame[["cell_id"]], on="cell_id", how="inner", validate="one_to_one")
    gdf = gdf.merge(frame, on="cell_id", how="inner", validate="one_to_one").reset_index(drop=True)
    return frame.set_index("cell_id").loc[gdf["cell_id"]].reset_index(), gdf


def run_spatial_presence_analysis(
    *,
    analysis_frame_csv: Path,
    grid_gpkg: Path,
    output_dir: Path,
    max_spatial_filters: int = 10,
    max_candidate_filters: int = 30,
    max_search_per_step: int = 15,
    min_delta_aic: float = 2.0,
) -> None:
    frame, gdf = _analysis_frame(analysis_frame_csv, grid_gpkg)
    weights = _queen_weights(gdf)
    filter_frame, filter_info = _candidate_spatial_filters(gdf, max_candidates=max_candidate_filters)
    model_frame = frame.copy()
    model_frame[filter_frame.columns] = filter_frame.reset_index(drop=True)
    fit_rows: list[dict[str, object]] = []
    coef_rows: list[dict[str, object]] = []
    filter_rows: list[dict[str, object]] = []

    for outcome_slug, outcome_label in OUTCOME_LABELS.items():
        count_col = f"{outcome_slug}_presence_image_count"
        intercept = _fit_nb_model(model_frame, count_col=count_col, terms=())
        null_llf = float(intercept.llf)
        for spec in MODEL_SPECS:
            selected_filters: list[str] = []
            result = None
            error = ""
            try:
                if spec.name == "intercept_only":
                    result = intercept
                elif spec.use_spatial_filters:
                    selected_filters, result = _forward_select_filters(
                        model_frame,
                        count_col=count_col,
                        base_terms=spec.base_terms,
                        candidate_cols=filter_frame.columns.tolist(),
                        max_filters=max_spatial_filters,
                        max_search_per_step=max_search_per_step,
                        min_delta_aic=min_delta_aic,
                    )
                else:
                    result = _fit_nb_model(model_frame, count_col=count_col, terms=spec.base_terms)
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"

            moran_i = np.nan
            moran_p = np.nan
            converged = False
            if result is not None:
                moran_i, moran_p = _moran_from_result(result, weights)
                converged = bool((getattr(result, "mle_retvals", {}) or {}).get("converged", True))
            row = {
                "outcome_slug": outcome_slug,
                "outcome_label": outcome_label,
                "model_name": spec.name,
                "model_label": spec.label,
                "nobs": int(len(model_frame)),
                "log_likelihood": float(result.llf) if result is not None else np.nan,
                "aic": float(result.aic) if result is not None else np.nan,
                "alpha": float(result.params.get("alpha", np.nan)) if result is not None else np.nan,
                "converged": converged,
                "error_message": error,
                "n_spatial_filters": int(len(selected_filters)),
                "residual_moran_i": moran_i,
                "residual_moran_p": moran_p,
            }
            row.update(_pseudo_r2(pd.Series(row), null_llf))
            fit_rows.append(row)

            if result is not None:
                coef_rows.extend(
                    _coefficient_rows(
                        result,
                        outcome_slug=outcome_slug,
                        outcome_label=outcome_label,
                        model_name=spec.name,
                        filter_cols=selected_filters,
                    )
                )
            for filter_col in selected_filters:
                info = filter_info.loc[filter_info["filter_col"].eq(filter_col)].iloc[0]
                filter_rows.append(
                    {
                        "outcome_slug": outcome_slug,
                        "outcome_label": outcome_label,
                        "model_name": spec.name,
                        "filter_col": filter_col,
                        "eigenvalue": float(info["eigenvalue"]),
                    }
                )

    fit_df = pd.DataFrame(fit_rows)
    if not fit_df.empty:
        intercept_aic = fit_df.loc[fit_df["model_name"].eq("intercept_only"), ["outcome_slug", "aic"]].rename(
            columns={"aic": "intercept_aic"}
        )
        spatial_aic = fit_df.loc[fit_df["model_name"].eq("spatial_only"), ["outcome_slug", "aic"]].rename(
            columns={"aic": "spatial_only_aic"}
        )
        fit_df = fit_df.merge(intercept_aic, on="outcome_slug", how="left", validate="many_to_one")
        fit_df = fit_df.merge(spatial_aic, on="outcome_slug", how="left", validate="many_to_one")
        fit_df["delta_aic_vs_intercept"] = fit_df["intercept_aic"] - fit_df["aic"]
        fit_df["delta_aic_vs_spatial_only"] = fit_df["spatial_only_aic"] - fit_df["aic"]

    coef_df = pd.DataFrame(coef_rows)
    if not coef_df.empty:
        coef_df["q_value_bh"] = coef_df.groupby("model_name", group_keys=False)["p_value"].transform(_bh)
    filter_df = pd.DataFrame(filter_rows)

    output_dir.mkdir(parents=True, exist_ok=True)
    fit_df.to_csv(output_dir / "spatial_model_fit_summary.csv", index=False)
    coef_df.to_csv(output_dir / "spatial_model_coefficients.csv", index=False)
    filter_df.to_csv(output_dir / "spatial_filter_selection.csv", index=False)
    _write_summary(output_dir / "spatial_model_summary.md", fit_df)


def _write_summary(output_path: Path, fit_df: pd.DataFrame) -> None:
    lines = [
        "# Spatially Adjusted Presence Analysis",
        "",
        "Models add Moran eigenvector spatial filters to the same offset negative-binomial presence specification.",
        "",
    ]
    for outcome_slug in fit_df["outcome_slug"].drop_duplicates().tolist():
        subset = fit_df.loc[fit_df["outcome_slug"].eq(outcome_slug)].copy()
        if subset.empty:
            continue
        best = subset.sort_values("aic").iloc[0]
        combined = subset.loc[subset["model_name"].eq("surface_plus_function_plus_spatial")].iloc[0]
        lines.append(
            f"- {best['outcome_label']}: best={best['model_label']} "
            f"(AIC={float(best['aic']):.1f}, residual Moran I={float(best['residual_moran_i']):.3f}); "
            f"surface+function+spatial uses {int(combined['n_spatial_filters'])} filters."
        )
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
