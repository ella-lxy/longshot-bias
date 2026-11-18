# Data dictionary

Public CSVs are aggregate research outputs, not independent contract observations. Dates, contracts and parents have different denominators. A parent is one city's weather event on one date; multiple buckets share its outcome.

## `results/tables/evaluation_results.csv`

One row per strategy and retrospective period (four rows total).

| Columns | Meaning |
| --- | --- |
| `partition`, `strategy` | Validation/replication and frozen H1/H2 rule |
| `verified_parents`, `verified_dates` | Source-verified population available in the period |
| `signals`, `parents`, `signal_dates` | Qualifying contracts, contributing events and dates before entry-price filtering |
| `YES_winners` | Number of signal contracts whose YES outcome won; adverse to H1, favorable to H2 |
| `mean_price_equal_parent`, `win_frequency_equal_parent` | Average within-parent price/outcome, then average across contributing parents |
| `residual_equal_parent`, `residual_equal_contract` | Outcome minus YES price; negative means fewer wins than implied in this sample |
| `filled_proxy_contracts`, `filled_proxy_parents`, `filled_proxy_dates` | Conditional entries with qualifying side-specific trade prices; not proven fills |
| `skipped_missing_entry`, `cap_skips` | Signals lacking eligible entries or exceeding the frozen capital limit |
| `earmarked_capital`, `principal`, `uninvested_earmarks` | USD allocated before filtering, invested in the simulation, and left uninvested |
| `gross_pnl`, `ROI` | Conditional USD profit and profit divided by invested principal |
| `equal_parent_ROI` | Alternative mean event ROI, not the primary capital-weighted ROI |
| `adverse_contracts`, `adverse_dates`, `adverse_loss` | Losing entry counts, dates and aggregate loss |
| `largest_contract_loss`, `worst_date_pnl` | Concentration diagnostics in USD |
| `break_even_cost_cents` | Gross profit divided by shares, in cents/share; not a verified fee |
| `executable_policy_result`, `verified_executable_fills` | Explicit absence of identified executable policy returns/fills |

Probabilities, residuals and ROI are stored as fractions: `0.01` means one percentage point for a residual, or 1% for an investment return. Presentation tables multiply by 100. These quantities are not interchangeable.

## Other tables

- `sample_counts.csv`: candidate parents, verified parents and distinct dates by partition. The total row must not be added again to the component rows.
- `candidate_selection_audit.csv`: twelve equal-parent development candidates, horizons, bands, support counts, residuals, economic index `(p-y)/(1-p)`, failed gates and selection reasons. The index assumes complementary-price NO entry; it is not actual simulated ROI.
- `evaluation_uncertainty.csv`: saved estimates and 95% percentile limits by metric, period, strategy and calendar-block length. The primary length is two days; seven days is sensitivity. These are saved inference outputs, not bootstrap draws.
- `cost_sensitivity.csv`: assumed cents/share, USD cost, conditional PnL and ROI under two denominators. Historical fees were not verified.
- `development_coverage_totals.csv`: missing, partial and complete YES-vector counts by horizon.
- `matched_horizon_calibration.csv`: original and matched-parent development estimates. This is a diagnostic, not reselection.
- `robustness_range_summary.csv`: ranges of leave-date/city-out estimates from the original analysis.
- `WU_disagreement_strata.csv`: aggregate source disagreement rates by city, month, station and rule sub-regime. Strata overlap; do not sum across levels.
- `H2_matching_summary.csv`: crossing targets and matched controls; one control per evaluation period is insufficient for a crossing-specific conclusion.

`results/provenance/` contains the frozen candidate grid, chosen rule, audit-completion and evaluation-access records. Their historical file hashes refer to local archived inputs, not to a claim those inputs are publicly distributed.
