# Figure Provenance

Final manuscript figure PNG/PDF assets are intentionally not redistributed in this
standalone package. The package instead provides the data products and scripts
needed to regenerate audit figures/tables from the validation, detection, and
100 m spatial-analysis products.

Generate the data-driven reproducibility figures with:

```bash
python scripts/08_build_figures.py
```

Generated outputs are written under:

```text
outputs/figures/generated/
```

The final submission folder is `manuscript_cowork/20260618_final`. During package
preparation, the embedded main-text and supplementary figure media in the 20260618
DOCX files were checked against the 20260614 final figure media by image hash and
matched. The 20260618 supplementary table order is used here: Supplementary Table
S5 is API cost estimates and Supplementary Table S6 is the YOLO26n baseline.

Retained lightweight manuscript reference tables are packaged under:

```text
data/provided/tables/
```

To copy those tables into the output folder:

```bash
python scripts/08_build_figures.py --copy-provided --no-generate
```

Table copies are written to:

```text
outputs/figures/reference_assets/tables/
```

Map outputs follow the manuscript black-frame convention:

- `carto-positron` basemap
- basemap alpha `0.65`
- `paper-contrast` color preset where available
- DMS longitude/latitude coordinate labels
- at most 3 coordinate ticks and coordinate grid where supported

The generated offline 100 m map validates the metric grid and uses the manuscript
black-frame coordinate style, but it does not request remote basemap tiles so that
the default package run stays network-free.

Fresh parent-repository manuscript asset rebuilding is available with:

```bash
python scripts/08_build_figures.py --rebuild
```

The rebuild path reuses the established manuscript asset-generation scripts in
the parent repository and is not required for the standalone package.
