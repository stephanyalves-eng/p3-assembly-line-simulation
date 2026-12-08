# Assembly Line Simulation portfolio video: narration script

Video: `assembly-line-simulation-portfolio.mp4` (1920x1080, 30 fps, H.264 High + AAC, about 71 s,
`+faststart`). Narration: ElevenLabs voice "Stephany's clone" (`eleven_multilingual_v2`, speed
1.12), one continuous take per scene; subtitles placed with the take's character timestamps.
Subtitles: `assembly-line-simulation-portfolio.en.srt` and `.en.vtt` (also burned in). Thumbnail:
`assembly-line-simulation-portfolio-thumbnail.png`. Source of truth for the spoken text:
`source/narration.json` (one scene = one take, one cue = one subtitle). Render instructions:
`source/README.md`.

Angle: industrial optimization. Current state, bottleneck identification, scenario simulation and
the decision.

**Data.** The line is fictional. Tasks, times, precedence, MTBF, MTTR, rework rates, inventory
counts, staffing and intervention costs are illustrative values written for the project
(`data/README.md`). The only public input is the aircraft rate: Boeing's Q2 2026 Form 10-Q
describes the 737 moving from 42 to 47 aircraft per month. Every result on screen comes from the
SimPy model in this repository, not from a plant. Every screen carries an "Illustrative line data ·
Public rate anchor" chip, and the narration and end card say the line is fictional and only the
aircraft rates are public. No result is presented as a measured or realized improvement.

## Script

| # | Scene | Narration | On screen |
|---|---|---|---|
| 01 | Problem | A public Boeing filing has the 737 moving from forty-two to forty-seven a month. | Project GitHub banner (`docs/media/banner-github-1280x640.png`), then the ramp-up: 42 to 47 aircraft |
| 02 | Problem | A fictional panel line must go from one sixty-eight to one eighty-eight panels. | 168 to 188 panels (4 per aircraft); takt 112.5 to 100.5 min |
| 03 | Problem | Which fix closes that gap most cheaply? | Business question: lowest cost per extra panel |
| 04 | Method | On illustrative line data, a SimPy model with failures and rework is checked against queueing theory. | Three cards: current-state VSM and takt (10.4 days, 4.0%), RPW balancing (104 to 97 min, 87.9% to 94.2%, station bars drawn from the data), SimPy model with the Welch plot (`reports/figures/welch_wip.png`) |
| 05 | Bottleneck | At forty-seven, takt is a hundred point five minutes. Station S3 needs a hundred four. | Work content per station against takt at 42 and 47, S3 highlighted |
| 06 | Bottleneck | The line makes one seventy-one point seven panels a month. | 171.7 ± 0.3 against 188; lead time 33.4 working days; busy time per station (S3 96.2%) |
| 07 | Bottleneck | Breakdowns and rework explain only ten of the sixteen missing panels. | S3 loss Pareto drawn from the OEE table: 706, 345 and 5 min a month; 1,056 min, about 10 panels; gap 16.3 |
| 08 | Scenarios | In seven scenarios, an extra buffer and standard work add nothing measurable. | Scenario throughput figure (`reports/figures/scenarios_throughput.png`), C and D highlighted; gains −0.1 ± 0.5 and 0.0 ± 0.5 |
| 09 | Scenarios | Rebalancing reaches one eighty-seven point one, at a hundred sixty-one dollars per extra panel. | B highlighted; +15.5 panels, US$ 161, 0.9 short of 188 |
| 10 | Decision | The A3 recommends adding shorter repairs: three hundred thirty-six dollars per panel to meet demand, against seven fifty-five for a sixth station. | A3 (`reports/figures/A3.png`): recommendation, then rows F and G of the countermeasures table; F 187.9 ± 0.2; overtime alternative US$ 173 shown as an estimate |
| 11 | Decision | First, releasing kits at the bottleneck's pace cuts lead time from thirty-three days to two. | A3 follow-up bullet highlighted; 33.4 to 2.2 working days (drum-buffer-rope) |
| 12 | Close | Assembly Line Simulation. Signal and Structure. | End card with the SA monogram |
| 13 | Close | The line is fictional. Only the aircraft rates are public. | Repository link; data statement |

165 words.

## Evidence for each figure

`check_narration` in `source/build_video.py` recomputes these values from the committed files and
stops the build if a spoken or on-screen figure no longer matches (20 checks).

| Figure | Value in the data | Source |
|---|---|---|
| 737 from 42 to 47 aircraft a month, public | Boeing Q2 2026 Form 10-Q, cited | README "Business question"; `data/README.md` |
| Fictional line, 168 to 188 panels | 4 panels per aircraft; demand 188 at 47 | README; `reports/tables/scenarios.json` (`demand`) |
| Takt 112.5 and 100.5 min | 315 working hours a month | `reports/balancing.md` (Takt table); `reports/tables/oee.json` (`takt_min` 100.53) |
| Illustrative data, SimPy, failures and rework | 25 tasks, 5 stations, lognormal times, exponential failures, rework routed back from S5 | README "Data" and "Base simulation model"; `data/line_definition.yaml` |
| Checked against queueing theory | M/M/1 closed form L = 4, W = 40 min inside the 95% intervals | `reports/tables/validation.json` (`mm1.rows[].covered`); `reports/validation.md` |
| VSM lead time 10.4 days, value-added ratio 4.0% (on screen) | current state at 42 aircraft | `reports/vsm_current.md` |
| RPW: 104 to 97 min, efficiency 87.9% to 94.2% (on screen) | 5 stations kept | `reports/balancing.md` |
| S3 needs 104 min, the largest station | loads 80, 88, 104, 98, 87 | `reports/tables/scenarios.json` (scenario A `stations[].load_min`) |
| 171.7 panels a month (± 0.3) | 171.66, half-width 0.33, 30 replications | `reports/tables/scenarios.json` (A) |
| Lead time 33.4 working days (on screen) | 33.45 | `reports/tables/scenarios.json` (A `lead_time_mean`) |
| S3 busy 96.2% (on screen) | 0.9624 | `reports/tables/oee.json` (`lines.A.stations.S3.busy`) |
| Ten of the sixteen missing panels | breakdowns 706 + rework 345 = 1,051 min a month / 104 min = 10.1 panels; gap 188 − 171.66 = 16.3 | `reports/tables/oee.json` (`minutes_per_month`); `reports/oee_toc.md` |
| Seven scenarios, 30 replications, same seeds | A to G, seed 20261201 | `reports/tables/scenarios.json`; `reports/scenarios.md` |
| Extra buffer (C) and standard work (D) add nothing measurable | gains −0.05 ± 0.53 and −0.02 ± 0.52 (intervals include zero) | `reports/tables/scenarios.json` (`gain_vs_a`, `gain_half_width`); `reports/costs.md` |
| Rebalancing reaches 187.1 at US$ 161 per extra panel | 187.14; +15.5 panels; US$ 2,500 a month / 15.5 | `reports/tables/scenarios.json` (B); `reports/costs.md` |
| A3 recommends adding shorter repairs (scenario F) | F = B + E (MTTR −40% at the bottleneck); meets demand; 187.9 ± 0.2 | README "Future state and A3"; `reports/A3.md`; `reports/tables/scenarios.json` (F `meets_demand`) |
| US$ 336 per panel, against US$ 755 for a sixth station | F and G cost per additional panel | `reports/costs.md` |
| Overtime alternative US$ 173 (on screen) | B + 1.4 h of overtime a month, an estimate, not a simulation run | `reports/costs.md` |
| Lead time from 33 days to 2 | 33.4 to 2.2 working days when kits are released every 110.1 min (drum-buffer-rope) | `reports/tables/oee.json` (`lines.A-DBR.lead_time_days`); `reports/oee_toc.md` |
| Only the aircraft rates are public | | README "Limitations"; `data/README.md` |

The costs are illustrative order-of-magnitude values (`data/intervention_costs.yaml`), not quotes.
"Shorter repairs" is scenario E's 40% lower mean time to repair at the crimping station, combined
with the RPW rebalance in F.
