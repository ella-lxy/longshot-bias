# Favorite–longshot bias in prediction markets

This project analyzes whether low-priced YES contracts (below 10%) in Polymarket daily-temperature markets win less frequently than their prices imply, and whether the apparent discrepancies can support profitable trading strategies. I first verified market outcomes against original weather records and analyzed historical contract prices. Based on the patterns observed in the development sample, I defined two trading rules and tested them on separate retrospective validation and replication periods.

**[Research paper (including technical appendix)](paper/research_paper.pdf)** · [Code and analysis steps](scripts/README.md) · [Reproducibility](docs/reproduction.md)

## Approach

The dataset contains **931 independently verified Weather Underground events** across **150 dates and 11 U.S. cities**, covering **9,443 mutually exclusive YES outcome buckets**. Of **1,271 attempted events**, 340 that did not pass source verification or related eligibility checks were excluded (not resampled). Markets resolved using other weather sources were not pooled into this sample.

To assess calibration, I compared each eligible contract's outcome (0 or 1) with its historical YES price. I averaged the (outcome - price) residuals within each weather event and across events. This **equal-event weighting** prevents an event with more observed contracts from dominating the results. I also examined the sensitivity of the findings to contract weighting and missing historical prices.

The analysis has two stages:

1. **Development:** Compare 12 combinations of price bands and checkpoints at 48, 24, and 12 hours before the end of the station-local observation day, using minimum sample-support requirements to select a rule.
2. **Retrospective evaluation:** Apply two fixed strategies to separate validation and replication periods, using recorded side-specific historical trade prices, portfolio sizing rules, calendar-block bootstrap intervals, and transaction-cost sensitivity checks.

The strategies are:

- **H1:** Buy NO when the corresponding YES contract trades below 10% at the 24-hour checkpoint.
- **H2:** Buy YES at the 12-hour checkpoint when its price has risen from below 10% at 24 hours to at least 10% at 12 hours.

## Results

| Strategy | Validation gross ROI | Replication gross ROI |
| --- | ---: | ---: |
| H1: Buy NO against YES below 10% at 24 h | +0.77% | −1.57% |
| H2: Buy YES after an upward 10% crossing | −54.68% | −25.53% |

The apparent longshot overpricing in the development sample did not hold up consistently in replication. The **95% bootstrap confidence intervals for these returns include zero**, and a hypothetical cost of **one cent per share** eliminates H1's small validation-period gain. Finding apparent probability miscalibration in a development sample did not establish a repeatable trading edge.

![H1 conditional gross returns with calendar-block uncertainty](paper/figures/h1_returns.png)

These are simulations using historical trade prices, not executable order-book quotes. Missing price observations and unobserved execution costs limit what the returns can tell us about live trading.

## Code and reproduction

The research code is in [`scripts/`](scripts/), with tests in [`tests/`](tests/). The public repository includes the modules needed to inspect the analysis and its main outputs, rather than every exploratory script produced during development.

To run the public checks and regenerate figures:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/run_tests.py
python scripts/reproduce_public.py
```

The public repository contains aggregate results but not the full raw provider data or transaction-level archives. The included tests and scripts can check published summaries and regenerate public figures, but cannot independently rerun every historical-data calculation or bootstrap interval from raw inputs. See [Reproduction Details](docs/reproduction.md) and the paper's data-availability discussion for the exact boundaries.

Code quality is checked with [Ruff](https://docs.astral.sh/ruff/); run `ruff check .` after installing Ruff. GitHub Actions also runs this check on pushes and pull requests.

## Related work

This study builds on Wolfers and Zitzewitz (2004) and Page and Clemen (2013) on probability calibration in prediction markets. It also examines how grouping contracts by event and differences in price coverage affect interpretations of favorite–longshot bias.
