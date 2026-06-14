from __future__ import annotations

import argparse
import csv
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from _bootstrap import bootstrap


CATEGORIES = ["total", "litter", "garbage_bag", "cardboard", "bulk_waste", "other"]
CATEGORY_LABELS = {
    "total": "Total",
    "litter": "Litter",
    "garbage_bag": "Garbage bag",
    "cardboard": "Cardboard",
    "bulk_waste": "Bulky waste",
    "other": "Other",
}
CATEGORY_COLORS = {
    "litter": "#4C78A8",
    "garbage_bag": "#F58518",
    "cardboard": "#54A24B",
    "bulk_waste": "#B279A2",
    "other": "#E45756",
}


def _matplotlib():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    return plt


def _save_figure(fig, path_base: Path) -> None:
    path_base.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path_base.with_suffix(".png"), dpi=220, bbox_inches="tight")
    fig.savefig(path_base.with_suffix(".pdf"), bbox_inches="tight")


def _format_axis(ax, *, title: str | None = None) -> None:
    if title:
        ax.set_title(title, fontsize=11, pad=10)
    ax.grid(True, axis="y", color="#d0d0d0", linewidth=0.7, alpha=0.8)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)


def _dms(value: float, is_lon: bool) -> str:
    hemi = ("E" if value >= 0 else "W") if is_lon else ("N" if value >= 0 else "S")
    value = abs(float(value))
    deg = int(value)
    minutes_float = (value - deg) * 60
    minutes = int(minutes_float)
    seconds = int(round((minutes_float - minutes) * 60))
    if seconds == 60:
        seconds = 0
        minutes += 1
    if minutes == 60:
        minutes = 0
        deg += 1
    return f"{deg}°{minutes:02d}'{seconds:02d}\"{hemi}"


def _set_dms_ticks(ax, bounds: tuple[float, float, float, float]) -> None:
    minx, miny, maxx, maxy = bounds
    xticks = np.linspace(minx, maxx, 3)
    yticks = np.linspace(miny, maxy, 3)
    ax.set_xticks(xticks)
    ax.set_yticks(yticks)
    ax.set_xticklabels([_dms(value, True) for value in xticks], fontsize=7)
    ax.set_yticklabels([_dms(value, False) for value in yticks], fontsize=7)
    ax.grid(True, color="#111111", linewidth=0.4, alpha=0.25)
    for spine in ax.spines.values():
        spine.set_color("#111111")
        spine.set_linewidth(1.2)


def _normalize_prompt_label_csv(path: Path) -> None:
    if path.suffix.lower() != ".csv":
        return
    with path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    if not rows or not rows[0] or rows[0][0].replace("_", "").lower() != "promptversion":
        return
    rows[0][0] = "prompt_label"
    for row in rows[1:]:
        if row and row[0]:
            row[0] = "final"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerows(rows)


def _copy_reference_assets(paths, output_dir: Path) -> None:
    sources = {
        paths.provided_data / "figures/maintext": output_dir / "reference_assets/maintext",
        paths.provided_data / "figures/supplementary": output_dir / "reference_assets/supplementary",
        paths.provided_data / "tables": output_dir / "reference_assets/tables",
    }
    copied_count = 0
    for source, target in sources.items():
        if not source.exists():
            raise FileNotFoundError(f"Packaged asset folder not found: {source}")
        target.mkdir(parents=True, exist_ok=True)
        for path in source.iterdir():
            if path.is_file() and not path.name.startswith("._"):
                copied = target / path.name
                shutil.copy2(path, copied)
                _normalize_prompt_label_csv(copied)
                copied_count += 1
    print(f"Copied packaged manuscript reference assets: {copied_count}")


def _validation_category_table(paths, tables_dir: Path) -> pd.DataFrame:
    metrics_path = paths.provided_data / "validation/ai_detection/gemini_final/combined/metrics.csv"
    metrics = pd.read_csv(metrics_path).iloc[0]
    rows = []
    for category in CATEGORIES:
        prefix = f"{category}_"
        rows.append(
            {
                "category": category,
                "category_label": CATEGORY_LABELS[category],
                "binary_accuracy": metrics.get(f"{prefix}binary_accuracy", metrics.get("binary_accuracy", np.nan)),
                "precision": metrics.get(f"{prefix}precision", np.nan),
                "recall": metrics.get(f"{prefix}recall", np.nan),
                "f1": metrics.get(f"{prefix}f1", np.nan),
                "count_mae": metrics.get(f"{prefix}count_mae", metrics.get("count_mae", np.nan)),
                "tp": metrics.get(f"{prefix}tp", np.nan),
                "fp": metrics.get(f"{prefix}fp", np.nan),
                "fn": metrics.get(f"{prefix}fn", np.nan),
                "tn": metrics.get(f"{prefix}tn", np.nan),
                "n_images": metrics.get("n_images", np.nan),
            }
        )
    out = pd.DataFrame(rows)
    out.to_csv(tables_dir / "validation_category_metrics.csv", index=False)
    return out


def _plot_validation(category_metrics: pd.DataFrame, figure_dir: Path) -> None:
    plt = _matplotlib()
    metrics = ["precision", "recall", "f1"]
    plot_df = category_metrics.set_index("category_label")[metrics]
    fig, ax = plt.subplots(figsize=(8.6, 4.6))
    x = np.arange(len(plot_df))
    width = 0.24
    colors = ["#4C78A8", "#F58518", "#54A24B"]
    for idx, metric in enumerate(metrics):
        ax.bar(x + (idx - 1) * width, plot_df[metric], width=width, label=metric.replace("_", " ").title(), color=colors[idx])
    ax.set_xticks(x)
    ax.set_xticklabels(plot_df.index, rotation=25, ha="right")
    ax.set_ylim(0, 1.02)
    ax.set_ylabel("Score")
    _format_axis(ax, title="Validation performance from human labels and final Gemini detections")
    ax.legend(frameon=False, ncol=3, loc="upper right")
    _save_figure(fig, figure_dir / "Figure_2_validation_performance_generated")
    plt.close(fig)


def _detection_year_summary(paths, tables_dir: Path) -> pd.DataFrame:
    root = paths.full_city_detection_root
    rows = []
    usecols = ["has_waste", "total_count", "cardboard", "garbage_bag", "litter", "bulk_waste", "other"]
    for csv_path in sorted(root.glob("*/*/streetview_waste_labels.csv")):
        view = csv_path.parent.parent.name
        year = int(csv_path.parent.name.replace("year_", ""))
        frame = pd.read_csv(csv_path, usecols=usecols)
        has_waste = frame["has_waste"].astype(str).str.lower().eq("yes") | (pd.to_numeric(frame["total_count"], errors="coerce").fillna(0) > 0)
        row = {
            "year": year,
            "view": view,
            "n_images": int(len(frame)),
            "waste_images": int(has_waste.sum()),
            "waste_image_rate": float(has_waste.mean()) if len(frame) else np.nan,
            "total_count": float(pd.to_numeric(frame["total_count"], errors="coerce").fillna(0).sum()),
            "mean_count_per_image": float(pd.to_numeric(frame["total_count"], errors="coerce").fillna(0).mean()) if len(frame) else np.nan,
        }
        for category in CATEGORIES[1:]:
            row[f"{category}_count"] = float(pd.to_numeric(frame[category], errors="coerce").fillna(0).sum())
        rows.append(row)
    out = pd.DataFrame(rows).sort_values(["year", "view"])
    out.to_csv(tables_dir / "full_city_detection_year_view_summary.csv", index=False)
    return out


def _plot_yearly_category_composition(summary: pd.DataFrame, figure_dir: Path) -> None:
    plt = _matplotlib()
    category_cols = [f"{category}_count" for category in CATEGORIES[1:]]
    yearly = summary.groupby("year", as_index=True)[category_cols].sum()
    fig, ax = plt.subplots(figsize=(8.6, 4.8))
    bottom = np.zeros(len(yearly))
    for category in CATEGORIES[1:]:
        values = yearly[f"{category}_count"].to_numpy(dtype=float)
        ax.bar(yearly.index.astype(str), values, bottom=bottom, label=CATEGORY_LABELS[category], color=CATEGORY_COLORS[category])
        bottom += values
    ax.set_ylabel("Detected item count")
    ax.set_xlabel("Panorama year")
    _format_axis(ax, title="Yearly category composition from full-city Gemini detections")
    ax.legend(frameon=False, ncol=3, fontsize=8)
    _save_figure(fig, figure_dir / "Figure_3_yearly_category_composition_generated")
    plt.close(fig)


def _plot_yearly_detection_rates(summary: pd.DataFrame, figure_dir: Path) -> None:
    plt = _matplotlib()
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.4), sharex=True)
    for view, group in summary.groupby("view"):
        group = group.sort_values("year")
        axes[0].plot(group["year"], group["waste_image_rate"], marker="o", label=view)
        axes[1].plot(group["year"], group["mean_count_per_image"], marker="o", label=view)
    axes[0].set_ylabel("Images with waste")
    axes[0].set_ylim(bottom=0)
    axes[1].set_ylabel("Mean detected count per image")
    axes[1].set_ylim(bottom=0)
    for ax, title in zip(axes, ["Waste image rate", "Mean count intensity"]):
        ax.set_xlabel("Panorama year")
        _format_axis(ax, title=title)
        ax.legend(frameon=False)
    fig.suptitle("Temporal patterns from full-city Gemini detections", fontsize=12)
    _save_figure(fig, figure_dir / "Figure_4_temporal_detection_trends_generated")
    plt.close(fig)


def _plot_grid_presence_map(paths, figure_dir: Path, tables_dir: Path) -> None:
    plt = _matplotlib()
    from streetview_waste_repro.grid import validate_metric_grid

    try:
        import geopandas as gpd
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("geopandas is required to generate the 100 m grid map.") from exc

    validate_metric_grid(paths.package_grid_100m, expected_cell_size_m=100)
    grid = gpd.read_file(paths.package_grid_100m)
    frame = pd.read_csv(paths.provided_data / "spatial/waste_environment_presence_100m/analysis_frame.csv")
    if "cell_id" not in grid.columns:
        raise ValueError("Provided 100 m grid must contain `cell_id`.")
    gdf = grid[["cell_id", "geometry"]].merge(frame[["cell_id", "total_presence", "image_count"]], on="cell_id", how="left")
    gdf = gdf.to_crs("EPSG:4326")
    gdf[["cell_id", "total_presence", "image_count"]].to_csv(tables_dir / "grid_total_presence_for_map.csv", index=False)

    fig, ax = plt.subplots(figsize=(7.4, 6.2))
    gdf.plot(
        column="total_presence",
        cmap="inferno",
        linewidth=0.15,
        edgecolor="#111111",
        legend=True,
        ax=ax,
        missing_kwds={"color": "#f2f2f2", "edgecolor": "#999999", "label": "Missing"},
    )
    ax.set_xlabel("")
    ax.set_ylabel("")
    _set_dms_ticks(ax, tuple(float(value) for value in gdf.total_bounds))
    ax.set_title("100 m Grid Total Waste Presence", fontsize=10, pad=10)
    fig.subplots_adjust(bottom=0.15)
    fig.text(0.5, 0.025, "Offline standalone map: no remote basemap tiles requested.", ha="center", fontsize=7)
    _save_figure(fig, figure_dir / "Figure_5_grid_total_presence_generated")
    plt.close(fig)


def _plot_spearman_heatmap(paths, figure_dir: Path, tables_dir: Path) -> None:
    plt = _matplotlib()
    source_dir = paths.provided_data / "spatial/waste_environment_presence_100m"
    frames = [
        pd.read_csv(source_dir / "surface_spearman_summary.csv"),
        pd.read_csv(source_dir / "function_indicator_spearman_summary.csv"),
    ]
    summary = pd.concat(frames, ignore_index=True)
    summary.to_csv(tables_dir / "presence_spearman_summary_for_figure.csv", index=False)
    matrix = summary.pivot(index="outcome_label", columns="predictor_label", values="spearman_rho")
    fig, ax = plt.subplots(figsize=(10.8, 4.8))
    image = ax.imshow(matrix.to_numpy(dtype=float), cmap="RdBu_r", vmin=-0.5, vmax=0.5, aspect="auto")
    ax.set_xticks(np.arange(matrix.shape[1]))
    ax.set_xticklabels(matrix.columns, rotation=35, ha="right", fontsize=8)
    ax.set_yticks(np.arange(matrix.shape[0]))
    ax.set_yticklabels(matrix.index, fontsize=8)
    ax.set_title("Raw Spearman correlations from the 100 m analysis frame", fontsize=11, pad=10)
    fig.colorbar(image, ax=ax, fraction=0.03, pad=0.02, label="Spearman rho")
    for spine in ax.spines.values():
        spine.set_color("#111111")
        spine.set_linewidth(1.0)
    _save_figure(fig, figure_dir / "Figure_7_spearman_correlations_generated")
    plt.close(fig)


def _plot_spatial_coefficients(paths, figure_dir: Path, tables_dir: Path) -> None:
    plt = _matplotlib()
    coef_path = paths.provided_data / "spatial/waste_environment_spatial_presence_100m/spatial_model_coefficients.csv"
    coef = pd.read_csv(coef_path)
    coef = coef.loc[(coef["model_name"] == "surface_plus_function") & (coef["term_group"] == "covariate")].copy()
    coef.to_csv(tables_dir / "spatial_presence_coefficients_for_figure.csv", index=False)
    coef["log_irr"] = np.log(pd.to_numeric(coef["irr"], errors="coerce"))
    matrix = coef.pivot(index="outcome_label", columns="term_label", values="log_irr")
    q_values = coef.pivot(index="outcome_label", columns="term_label", values="q_value_bh").reindex_like(matrix)

    fig, ax = plt.subplots(figsize=(10.8, 4.8))
    vmax = np.nanmax(np.abs(matrix.to_numpy(dtype=float)))
    vmax = max(vmax, 0.05)
    image = ax.imshow(matrix.to_numpy(dtype=float), cmap="RdBu_r", vmin=-vmax, vmax=vmax, aspect="auto")
    ax.set_xticks(np.arange(matrix.shape[1]))
    ax.set_xticklabels(matrix.columns, rotation=35, ha="right", fontsize=8)
    ax.set_yticks(np.arange(matrix.shape[0]))
    ax.set_yticklabels(matrix.index, fontsize=8)
    for y in range(matrix.shape[0]):
        for x in range(matrix.shape[1]):
            q = q_values.iloc[y, x]
            if pd.notna(q) and q < 0.05:
                ax.text(x, y, "*", ha="center", va="center", fontsize=10, color="#111111")
    ax.set_title("Spatially adjusted 100 m covariate effects from provided model outputs", fontsize=11, pad=10)
    fig.colorbar(image, ax=ax, fraction=0.03, pad=0.02, label="log(IRR)")
    for spine in ax.spines.values():
        spine.set_color("#111111")
        spine.set_linewidth(1.0)
    _save_figure(fig, figure_dir / "Figure_8_spatial_adjusted_effects_generated")
    plt.close(fig)


def _write_manifest(generated_dir: Path, rows: list[dict[str, str]]) -> None:
    manifest = generated_dir / "generation_manifest.csv"
    with manifest.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["output", "type", "source_data", "note"])
        writer.writeheader()
        writer.writerows(rows)


def _generate_from_packaged_data(paths, output_dir: Path) -> None:
    generated_dir = output_dir / "generated"
    figure_dir = generated_dir / "maintext"
    tables_dir = generated_dir / "tables"
    figure_dir.mkdir(parents=True, exist_ok=True)
    tables_dir.mkdir(parents=True, exist_ok=True)

    validation_metrics = _validation_category_table(paths, tables_dir)
    _plot_validation(validation_metrics, figure_dir)

    year_summary = _detection_year_summary(paths, tables_dir)
    _plot_yearly_category_composition(year_summary, figure_dir)
    _plot_yearly_detection_rates(year_summary, figure_dir)
    _plot_grid_presence_map(paths, figure_dir, tables_dir)
    _plot_spearman_heatmap(paths, figure_dir, tables_dir)
    _plot_spatial_coefficients(paths, figure_dir, tables_dir)

    rows = [
        {
            "output": "generated/maintext/Figure_2_validation_performance_generated.(png|pdf)",
            "type": "figure",
            "source_data": "data/provided/validation/human_annotation + data/provided/validation/ai_detection/gemini_final",
            "note": "Recomputed validation metrics are visualized by category.",
        },
        {
            "output": "generated/maintext/Figure_3_yearly_category_composition_generated.(png|pdf)",
            "type": "figure",
            "source_data": "data/provided/detections/full_city/gemini_final",
            "note": "Category counts are aggregated from the final full-city Gemini CSV files.",
        },
        {
            "output": "generated/maintext/Figure_4_temporal_detection_trends_generated.(png|pdf)",
            "type": "figure",
            "source_data": "data/provided/detections/full_city/gemini_final",
            "note": "Year/view trends are aggregated from the final full-city Gemini CSV files.",
        },
        {
            "output": "generated/maintext/Figure_5_grid_total_presence_generated.(png|pdf)",
            "type": "figure",
            "source_data": "data/provided/spatial/grid_100m + data/provided/spatial/waste_environment_presence_100m/analysis_frame.csv",
            "note": "Standalone offline 100 m map; no remote basemap tiles are requested.",
        },
        {
            "output": "generated/maintext/Figure_7_spearman_correlations_generated.(png|pdf)",
            "type": "figure",
            "source_data": "data/provided/spatial/waste_environment_presence_100m/*_spearman_summary.csv",
            "note": "Heatmap from recomputed/provided Spearman summaries.",
        },
        {
            "output": "generated/maintext/Figure_8_spatial_adjusted_effects_generated.(png|pdf)",
            "type": "figure",
            "source_data": "data/provided/spatial/waste_environment_spatial_presence_100m/spatial_model_coefficients.csv",
            "note": "Heatmap from the provided spatially adjusted model coefficients.",
        },
        {
            "output": "generated/tables/*.csv",
            "type": "table",
            "source_data": "packaged validation, detection, and 100 m spatial products",
            "note": "Intermediate tables used by the generated figures.",
        },
    ]
    _write_manifest(generated_dir, rows)
    print(f"Generated reproducibility figures/tables from packaged data: {generated_dir}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate manuscript-supporting figures/tables from packaged reproducibility data.")
    parser.add_argument(
        "--copy-provided",
        action="store_true",
        help="Also copy the packaged final manuscript PNG/PDF/table assets into outputs/figures/reference_assets/.",
    )
    parser.add_argument(
        "--no-generate",
        action="store_true",
        help="Skip data-driven generation and only copy reference assets when --copy-provided is set.",
    )
    parser.add_argument("--rebuild", action="store_true", help="Run parent-repository manuscript asset builders before generation/copying.")
    parser.add_argument("--output-dir", type=Path, default=None)
    args = parser.parse_args(argv)

    paths = bootstrap()
    output_dir = args.output_dir or (paths.package_root / "outputs/figures")
    output_dir.mkdir(parents=True, exist_ok=True)

    if args.rebuild:
        if not (paths.repo_root / "manuscript_cowork").exists():
            raise RuntimeError("--rebuild requires the full parent repository with manuscript_cowork/.")
        subprocess.run(
            [sys.executable, str(paths.repo_root / "manuscript_cowork/20260603_revision/asset_generation_scripts/build_assets_20260603_revision.py")],
            cwd=paths.repo_root,
            check=True,
        )
        print("Rebuilt parent-repository manuscript assets where the parent workflow is available.")

    if not args.no_generate:
        _generate_from_packaged_data(paths, output_dir)

    if args.copy_provided:
        _copy_reference_assets(paths, output_dir)

    if args.no_generate and not args.copy_provided:
        raise RuntimeError("Nothing to do: use default generation, or pass --copy-provided with --no-generate.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
