# Analysis code

The principal research workflow follows the **same definitions and calculations** as the completed study. The original versioned filenames are retained to preserve imports and paths used with the private archive.

| Step | Implementation | Role |
| --- | --- | --- |
| 1. Eligible markets and source checks | `weather_v3_catalog.py`, `weather_history_diversification.py`, `weather_final_protocol_v1.py` | Resolve market structure, sample dates, reconstruct weather outcomes and keep exclusions |
| 2. Development price construction | `weather_final_development_v1.py` | Select pre-checkpoint trade-price proxies; calculate calibration and record H1 selection |
| 3. Development diagnostics and freeze checks | `weather_frozen_development_audit_v1.py`, `weather_final_development_uncertainty_v1.py` | Audit selection inputs and calendar-block uncertainty |
| 4. Retrospective price retrieval | `weather_frozen_evaluation_collect_v1.py` | Guard fixed rules and retrieve evaluation transaction windows |
| 5. Fixed strategy evaluation | `weather_frozen_evaluation_analysis_v1.py` | H1/H2 signals, conditional trade-price portfolios, controls, costs, and uncertainty |
| 6. Independent verification | `weather_frozen_validation_v1.py` | Check original transaction pages, token links, entry choices and portfolio arithmetic |

`weather_common.py`, `weather_extract.py`, and `weather_validate_observations.py` are supporting utilities used by these stages. The versioned `v3_catalog` module is a source-dependency of the final sample code, not a separate public trading strategy.

## Commands available in a public checkout

```bash
python scripts/run_tests.py
python scripts/reproduce_public.py
python scripts/make_figures.py
```

- `run_tests.py` tests the preserved timing, price selection, source parsing, weighting, threshold and portfolio logic. Tests requiring unshared archive inputs are explicitly skipped.
- `reproduce_public.py` checks the saved candidate selection and aggregate portfolio identities, then regenerates **the same three figures used in the paper** under `tmp/reproduced_results/figures/`.
- `make_figures.py` independently regenerates those three plots from `results/tables/`; it never fetches market data.

With the private derived-data archive at the original relative paths, `python scripts/reproduce_archive.py` recomputes the saved portfolio and uncertainty outputs without overwriting the originals. The full collector stages require the cached inventories, source records and historical price records; they are not executable end-to-end from this small public checkout alone. See [`docs/reproduction.md`](../docs/reproduction.md).

All core research modules are kept unrefactored. Their public inclusion permits code inspection; it does not imply their original data dependencies are in Git.
