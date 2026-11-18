# Reproducing the study

There are three distinct levels of reproduction. The public repository provides the first; the remaining steps require original derived or raw observations stored outside Git.

## 1. Public results and source-code tests

Use Python 3.12 and install `requirements.txt`:

```bash
python -m pip install -r requirements.txt
python scripts/run_tests.py
python scripts/reproduce_public.py
```

The test suite exercises source interpretation, no-lookahead price selection, calibration weighting, H1/H2 threshold boundaries, missing-entry accounting, portfolio caps and a two-day block resampling routine. Tests that need original restricted files are explicitly skipped, not counted as passes.

`reproduce_public.py` verifies `ROI = gross_pnl / invested principal`, checks the saved signal and entry counts, confirms the support-gated H1 selection against the frozen rule, and checks agreement between the primary saved intervals and ROI estimates. It writes a checked evaluation table and **the paper's three plots** to `tmp/reproduced_results/`. This operates on *saved aggregate outputs*; it does not recalculate the 931 verified outcomes, the individual entries or the bootstrap distribution.

For plots only, run `python scripts/make_figures.py`. To rebuild the paper from its genuine LaTeX sources, install a TeX distribution with `pdflatex`, install `requirements-paper.txt`, and run `python scripts/build_paper.py`. This places the combined manuscript-plus-appendix PDF under `tmp/paper_build/`. Pass `--write-paper` only when intentionally refreshing `paper/research_paper.pdf`.

## 2. Recompute the conditional portfolio from the local archive

With the original processed data and event/price ledgers present at their expected paths:

```bash
python scripts/run_tests.py --full
python scripts/reproduce_archive.py
```

The archive reproduction calls the preserved evaluation implementation, redirects its outputs into `tmp/archive_reproduction/`, and compares evaluation results, portfolio ledger, transaction-cost sensitivities and saved bootstrap summaries. It does not overwrite the final research outputs.

Required inputs include:

- `data/processed/weather_final_protocol_v1/verified_event_records.csv`
- `data/processed/weather_frozen_evaluation_v1/evaluation_trade_observations.csv`
- `reports/weather_final_protocol_v1/H1_rule_freeze.json`
- `reports/weather_frozen_evaluation_v1/evaluation_access_started.json`
- Original evaluation outputs for comparison

These files are deliberately absent from the public repository. The code checks for their presence rather than substituting invented prices.

## 3. Reconstruct raw source data

The original workflow first retrieved a Gamma market inventory, resolved mutually exclusive bucket definitions and weather-source rules, sampled event dates, verified weather outcomes, and gathered historical trade data for the scheduled checkpoints. It used saved responses, request metadata, timeouts, and pagination/coverage checks. The relevant modules are mapped in [`scripts/README.md`](../scripts/README.md).

A fresh reconstruction is *not guaranteed to match the archived study*: source pages, history availability, and settlement/source revisions may have changed, and providers may restrict redistribution. A proper rerun should use a separate working directory to avoid changing the preserved frozen files or evaluation chronology.

**Methodological limits:** the reported evaluation is retrospective; not prospectively preregistered. The event-verified subset and recorded trade-price subset have nonrandom coverage. A historical print is not a contemporaneous executable ask, and fees, depth, fills and order latency were not observed. All published returns are conditional proxies, not actual execution results.
