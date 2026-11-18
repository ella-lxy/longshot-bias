# Aggregate research results

- [`tables/`](tables/) contains saved counts, selection decisions, capital/return summaries, uncertainty intervals and source-quality diagnostics. The definitions and units are in [`docs/data_dictionary.md`](../docs/data_dictionary.md).
- [`provenance/`](provenance/) contains the H1 rule freeze and timestamped research-boundary records. The canonical full protocol remains in [`reports/weather_final_protocol_v1/protocol.json`](../reports/weather_final_protocol_v1/protocol.json).

These are **saved research outputs**, not an independently reconstructed dataset. `python scripts/reproduce_public.py` verifies aggregate consistency and regenerates the **paper figures**, but individual observations and source responses are not in Git.
