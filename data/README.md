# Data availability

The full source dataset is not distributed in this repository. Raw Weather Underground pages, Polymarket/Gamma responses, per-contract historical transactions and derived event-level records were retained in the original local research archive. Public redistribution rights were not established for the full provider content.

The research paper uses **931 verified Weather Underground events** from **1,271 sampled candidates**, on **150 dates across 11 U.S. cities**. Verification is based on each market's stated source rule. Some events are excluded because the historical observation table and daily summary imply different winning buckets; these failures are reported, not silently replaced. Earlier METAR data and NOAA cases use different verification regimes and are not combined with the primary WU evaluation.

The public `results/tables/` directory contains aggregated development and evaluation tables. It does not contain the raw evidence needed to recompute outcomes or transaction-price histories. The raw/derived data dependencies and the limits of public reconstruction are detailed in [`docs/reproduction.md`](../docs/reproduction.md).

No source dataset or third-party content is relicensed by the repository's copyright notice.
