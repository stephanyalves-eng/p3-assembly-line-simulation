# Data sources

Raw files live in `data/raw/` and are never committed. Processed outputs go to `data/processed/`.

| Dataset | Source | Link | Extraction date | License |
|---------|--------|------|-----------------|---------|
| 737 rate transition, 42 to 47 aircraft per month (demand anchor only) | Boeing Form 10-Q, Q2 2026 (SEC EDGAR) | [ba-20260630.htm](https://www.sec.gov/Archives/edgar/data/0000012927/000162828026050038/ba-20260630.htm) | Not extracted; the two rate figures are cited | Public filing |
| `line_definition.yaml`: tasks, times, precedence, MTBF, MTTR, rework | Illustrative dataset written for this project | [line_definition.yaml](line_definition.yaml) | Not applicable (authored) | MIT, as the repository |
| `vsm_current.yaml`: current-state demand, staffing, inventory, and information flow | Illustrative dataset written for this project | [vsm_current.yaml](vsm_current.yaml) | Not applicable (authored) | MIT, as the repository |
| `vsm_future.yaml`: future-state targets (kits, finished goods), staffing, information flow | Illustrative dataset written for this project | [vsm_future.yaml](vsm_future.yaml) | Not applicable (authored) | MIT, as the repository |
| `intervention_costs.yaml`: one-time and monthly cost per intervention | Illustrative dataset written for this project | [intervention_costs.yaml](intervention_costs.yaml) | Not applicable (authored) | MIT, as the repository |

## Line definition (illustrative)

`line_definition.yaml` describes a **fictional** subassembly line for an electrical distribution panel, fitted 4 times per aircraft. It does not describe any real company's line. Only the aircraft rates come from a public source.

- **Calendar:** 21 working days, 2 shifts of 7.5 net hours per month (315 hours).
- **Demand:** 4 panels per aircraft, so 168 panels per month at 42 aircraft and 188 at 47.
- **Tasks:** 25 tasks with mean time, standard deviation and immediate predecessors. The standard deviation is 10% of the mean, except harness routing and crimping (T12 to T15), where it is 20%.
- **Stations:** 5 stations in flow order, each with MTBF and MTTR (minutes of operating time) and a rework rate. Defects are found at the S5 tests and the unit returns to the station that caused them. S5 has no rework rate of its own.
- **Buffers:** capacity between consecutive stations (6, 10, 3 and 4 panels), set equal to the inventory counted for the current-state VSM.
- **Calibration:** S3 MTBF was raised from 900 to 1,200 minutes after the first simulation pilot showed the current line falling short of 168 panels per month even at 42 aircraft. That pilot ran an earlier model version with a rework routing error (see the README limitations).
- **Current assignment:** each task's `station` field is the as-is balance that the balancing and simulation stages start from.

`src/line.py` loads the file and rejects it if the precedence graph has a cycle, a predecessor or station is unknown, a task sits in an earlier station than one of its predecessors, a station has no tasks, or a time or rate is out of range.

## Intervention costs (illustrative)

`intervention_costs.yaml` holds **fictional** order-of-magnitude costs in USD for the scenario interventions (B rebalancing, C extra buffer, D standard work, E TPM/SMED at S3; F combines B and E). They are estimates written for this project, not quotes. One-time investments are spread over 24 months.
