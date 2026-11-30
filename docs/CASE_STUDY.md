# Ramping a subassembly line from 42 to 47 aircraft a month

**Assembly line simulation for rate ramp-up** · Stephany Alves · Signal & Structure

One question, one model, one recommendation: the current line cannot make 188 panels a month at 47 aircraft, and the recommended way to get there is to **rebalance the work and shorten repairs on the crimping work** (scenario F), after first releasing kits at the pace of the bottleneck, which costs almost nothing.

> The line is **fictional and illustrative**: tasks, times, failure rates, inventories and costs were written for this project. Only the aircraft rates are public (Boeing Q2 2026 10-Q). The method is the point; no number below is a plant measurement.

---

## 01 — Signal: can the line keep up?

An electrical distribution panel is fitted 4 times per aircraft, so the move from 42 to 47 aircraft a month takes demand from 168 to 188 panels in 315 working hours. Takt falls from 112.5 to 100.5 minutes per panel.

- The bottleneck, S3 (main harness and crimping), needs 104 minutes per panel: it fits the 42-aircraft takt and not the 47.
- The current-state value stream has a lead time of 10.4 working days and a value-added ratio of 4.0%; almost all of the lead time is inventory.
- Simulated at 47 aircraft, the current line makes **171.7 ± 0.3 panels a month**, 16 short, and the queue of kits waiting to start never stops growing.

## 02 — Structure: how the line was examined

1. **Line data:** 25 tasks with mean, standard deviation and precedence; MTBF, MTTR and rework rate per station; buffers between stations.
2. **Takt and balancing:** the Ranked Positional Weight heuristic, checked against a published example, moves the largest station from 104 to 97 minutes with the same five stations (balance efficiency 87.9% → 94.2%).
3. **Discrete-event simulation in SimPy:** lognormal task times, finite buffers that block, breakdowns and repairs, rework sent back to the station that caused it, a 12-month warm-up and 30 replications per scenario with common random numbers.
4. **Validation:** reduced to M/M/1 the model puts the closed-form L = 4 and W = 40 min inside its 95% intervals (4.00 and 39.95); WIP equals throughput × lead time at 42 aircraft (5.8 and 5.8).
5. **Economics and constraints:** cost per additional panel for each intervention, OEE per station, and the five focusing steps of the Theory of Constraints.

## 03 — Decision: what the evidence says

| Scenario at 47 aircraft | Panels/month (95% CI) | Gain over A | Cost per extra panel |
|---|---|---|---|
| A Base (current line) | 171.7 ± 0.3 | – | – |
| B Rebalanced (RPW) | 187.1 ± 0.3 | +15.5 | US$ 161 |
| C Extra buffer before the bottleneck (+5) | 171.6 ± 0.4 | -0.1 | no measurable gain |
| D Standard work (task SD -30%) | 171.6 ± 0.4 | -0.0 | no measurable gain |
| E TPM/SMED at the bottleneck (MTTR -40%) | 174.2 ± 0.4 | +2.5 | US$ 1,179 |
| F Rebalanced + TPM/SMED (B + E) | 187.9 ± 0.2 | +16.2 | US$ 336 |
| G Six stations (RPW at 82 min) | 188.0 ± 0.0 | +16.3 | US$ 755 |
| B + 1.4 h overtime a month (estimate) | 188 | +16.3 | US$ 173 |

- **The gap is capacity, not waste.** S3's OEE is 94.5%. Breakdowns (706 min a month) and rework passes (345 min) are almost all of its losses, worth about 10 panels against a gap of 16.
- **A buffer and standard work do nothing here.** S3 is practically never starved or blocked, so protecting it or smoothing its input cannot raise its output.
- **Rebalancing is the big lever.** B reaches 187.1 panels for US$ 161 per extra panel; shorter repairs on top (F) close the last panel and reach the demand (187.9 ± 0.2).
- **A sixth station also works** (188.0 ± 0.0) but costs US$ 755 per extra panel, because it adds two operators for less than one panel beyond B.

**Recommendation (A3):**

1. Release kits at the pace the bottleneck actually delivers. On the current line this alone cuts lead time from 33.4 to 2.2 working days at practically the same output.
2. Rebalance the work into five stations of 96 to 97 minutes.
3. Cut repair time on the crimping work by 40% (quick-change tooling, spare parts, repair standard).
4. Track output weekly against 188; if the thin margin is not enough, a little overtime closes the gap (1.4 hours a month after B).

## 04 — Impact: what changes

| | Current line | Recommended line (F) |
|---|---|---|
| Panels per month at 47 aircraft | 171.7 | 187.9 |
| Lead time in the line (working days) | 33.4 | 1.6 |
| Value-stream lead time (working days) | 10.4 (at 42) | 4.3 (at 47) |
| Value-added ratio | 4.0% | 9.8% |
| Monthly cost of the change | – | US$ 5,458 |

Adding the shorter repairs on top of the rebalance costs US$ 3,901 per extra panel: expensive per unit, but it is what turns "almost" into the demand.

## What I would do with real plant data

- Time-study the tasks and fit their distributions instead of assuming a lognormal with a fixed coefficient of variation.
- Take MTBF and MTTR from maintenance records per machine, not per station, and check whether failures depend on time or on cycles.
- Validate the model against a month of real output and WIP before trusting any scenario.
- Price the interventions with real quotes and labor rates, and add the cost of missed panels so the decision weighs both sides.

## Limitations

- Every input except the aircraft rates is illustrative.
- An earlier model version sent reworked panels back through every downstream station; it was fixed, the reports were regenerated, and the v0.1 release notes say so.
- Rework is assumed to fix the defect at the first attempt; failures are time-based; supplier shortages and shift patterns are not modeled.
- The overtime option is an estimate from the simulated hourly rate, not a simulation run.

## Sources and code

- Demand anchor: [Boeing Form 10-Q, Q2 2026](https://www.sec.gov/Archives/edgar/data/0000012927/000162828026050038/ba-20260630.htm).
- Reports: [VSM current](../reports/vsm_current.md), [balancing](../reports/balancing.md), [validation](../reports/validation.md), [scenarios](../reports/scenarios.md), [costs](../reports/costs.md), [OEE and TOC](../reports/oee_toc.md), [VSM future](../reports/vsm_future.md), [A3](../reports/A3.pdf).
- Generated by `python -m src.case_study` from the saved results; do not edit by hand.
