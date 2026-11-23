# Favorite–longshot bias in prediction markets

This project examines whether low-priced (<10%) contracts in Polymarket daily-temperature markets win less often than their prices imply, and whether we can exploit such patterns to trade profitably. I use original-source weather verification and historical trade price observations for data exploration in the first stage, then derive and test two strategies from observed patterns. The main result is that an apparent pricing pattern in development data did not produce reliable profits in separate retrospective evaluations.

**[Research paper (including technical appendix)](paper/research_paper.pdf)** · [Code and analysis steps](scripts/README.md) · [Reproducibility](docs/reproduction.md)

## Approach

The dataset contains **931 independently verified Weather Underground events**, sampled across **150 dates and 11 U.S. cities**, with **9,443 mutually exclusive YES buckets**. There were 1,271 candidate events; unsuccessful source checks were excluded but not replaced with new events to avoid potential bias. Markets using other resolution sources were not pooled into this sample.

For calibration, I compare each eligible contract's outcome (0 or 1) with its historical YES price. I average within each weather event, then across events, so a city/date with more observed buckets does not receive more weight. I also examine the sensitivity to contract weighting and missing prices.

The analysis has two stages:

1. **Explore and select.** Compare 12 combinations of price band and timing (48, 24, and 12 hours before local midnight) using development data. H1 buys NO against YES prices below 10% at 24 hours, which had apparent overpricing. H2 buys YES at 12 hours after a contract crosses upward from below 10% at 24 hours.
2. **Evaluate fixed rules.** Apply both rules without changing their thresholds to separate retrospective validation and replication periods. Simulate entries using recorded side-specific trade prices, with fixed per-event sizing, a portfolio cap, cost scenarios, and date-block uncertainty estimates.

## Results

| Strategy | Validation gross ROI | Replication gross ROI |
| :-- | --: | --: |
| H1: buy NO against YES below 10% at 24 h | +0.77% | −1.57% |
| H2: buy YES after an upward 10% crossing | −54.68% | −25.53% |

All primary 95% uncertainty intervals include zero. A hypothetical 1¢-per-share cost eliminates H1's small gain. Neither rule establishes dependable profitability.

![H1 conditional gross returns with calendar-block uncertainty](paper/figures/h1_returns.png)

## Code and reproduction

The source code is in [`scripts/`](scripts/README.md), with synthetic tests in `tests/`. Versioned module filenames reflect the original calculation code. Only modules used by that workflow are in the public repository; earlier pilots and abandoned implementations are not needed to follow the final analysis.

The public checkout can check the **saved aggregate results**, run core logic tests, and regenerate the paper figures:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/run_tests.py
python scripts/reproduce_public.py
```

Raw provider responses, event-level verified outcomes, historical transaction observations, and complete trade ledgers are not distributed here. Therefore a public checkout **cannot independently reconstruct the full dataset or re-estimate the bootstrap intervals**. See [reproduction details](docs/reproduction.md), [data availability](data/README.md), and [aggregate column definitions](docs/data_dictionary.md). The [paper sources](paper/manuscript.tex) and [figure generator](scripts/make_figures.py) are also included.

## Related work

The study builds on prediction-market calibration research by [Wolfers and Zitzewitz (2004)](https://doi.org/10.1257/0895330041371321) and [Page and Clemen (2013)](https://doi.org/10.1111/j.1468-0297.2012.02561.x), and discusses favorite–longshot bias, contract grouping, and related weather-market analysis in the paper's references.
