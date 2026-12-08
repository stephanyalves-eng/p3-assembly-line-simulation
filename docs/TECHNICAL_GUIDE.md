# Technical guide

This repository is a reproducible discrete-event analysis of a fictional subassembly line. It demonstrates takt, line balancing, SimPy simulation, model validation, scenario comparison, cost ranking, OEE, Theory of Constraints, value stream mapping, and an A3 recommendation. It is not a deployed manufacturing control system.

## Prerequisites

- Python 3.11 or newer, as declared in `pyproject.toml`.
- Python 3.12 for the CI environment.
- `pip`.
- IBM Plex fonts for local PDF generation through `src/a3.py`. PDF generation may differ when those fonts are unavailable.
- Optional Jupyter support for the notebooks.

The core commands do not require credentials or environment variables. The optional voice-generation workflow in `docs/media/video/source/` requires `ELEVENLABS_API_KEY` and is documented separately in `docs/media/video/source/README.md`.

## Installation

```bash
python -m venv .venv
source .venv/Scripts/activate   # Windows Git Bash
# source .venv/bin/activate     # macOS or Linux
pip install -r requirements.txt
nbstripout --install
```

The main dependencies are SimPy, PyYAML, NumPy, SciPy, pandas, DuckDB, Matplotlib, ReportLab, pypdfium2, pytest, Ruff, Jupyter, and nbstripout.

## Quick execution

Run report generators from the repository root:

```bash
python -m src.vsm
python -m src.balancing
python -m src.simulation
python -m src.validation
python -m src.scenarios
python -m src.costs
python -m src.oee
python -m src.a3
python -m src.case_study
python -m src.banner
```

Generators write Markdown, JSON, and image or PDF outputs to `reports/` or `docs/media/`. They are the source of truth for generated documentation. Do not edit generated report files by hand.

The same analysis can be explored in `notebooks/01_balancing.ipynb`, `notebooks/02_validation.ipynb`, and `notebooks/03_scenarios.ipynb`.

There is no separate demo server or deployment step. The repository's normal mode is a local, deterministic, illustrative analysis. The `dashboard/` directory is currently a placeholder and is not an implementation.

## Repository layout

| Path | Responsibility |
|---|---|
| `data/line_definition.yaml` | 25 tasks, task precedence, stations, current balance, failure rates, rework rates, buffers, calendar, and demand |
| `data/vsm_current.yaml` | Current-state staffing, inventory, value classification, and information flow |
| `data/vsm_future.yaml` | Future-state staffing, information, kits, and finished goods |
| `data/intervention_costs.yaml` | Illustrative intervention investments and recurring costs |
| `src/line.py` | YAML loading and structural validation |
| `src/takt.py` | Takt calculations |
| `src/balancing.py` | Ranked Positional Weight balancing and efficiency measures |
| `src/simulation.py` | SimPy discrete-event model |
| `src/scenarios.py` | Scenario definitions and 30-replication runs |
| `src/validation.py` | M/M/1, Little's Law, and Welch warm-up checks |
| `src/oee.py` | Station OEE and Theory of Constraints results |
| `src/costs.py` | Monthly cost and cost per additional panel |
| `src/vsm.py` | Current- and future-state VSM reports |
| `src/a3.py` | One-page A3 Markdown and PDF |
| `src/case_study.py` | Case-study Markdown |
| `tests/` | Unit and report-consistency tests |
| `reports/` | Generated Markdown, JSON, figures, and PDF |
| `docs/` | Technical design, case study, media, and this guide |

## Architecture and data flow

```mermaid
flowchart LR
  DATA[data/*.yaml] --> LOAD[src/line.py\nsrc/vsm.py]
  LOAD --> TAKT[src/takt.py\nsrc/balancing.py]
  LOAD --> MODEL[src/simulation.py]
  TAKT --> SCEN[src/scenarios.py]
  MODEL --> SCEN
  SCEN --> VAL[src/validation.py]
  SCEN --> OEE[src/oee.py]
  SCEN --> COST[src/costs.py]
  VAL --> REPORTS[reports/*.md\nreports/tables/*.json\nreports/figures/*]
  OEE --> REPORTS
  COST --> REPORTS
  REPORTS --> A3[src/a3.py]
  REPORTS --> CASE[src/case_study.py]
  A3 --> DOC[reports/A3.pdf\nreports/A3.md]
  CASE --> DOC2[docs/CASE_STUDY.md]
```

`src/line.py` loads and validates YAML inputs. `src/takt.py` converts available monthly working minutes and panel demand into takt time. `src/balancing.py` assigns tasks using Ranked Positional Weight logic and computes load, efficiency, and smoothness.

`src/simulation.py` models stations as SimPy resources. Kitted panels enter a fixed push release interval. Station task times are lognormal, failures use exponential MTBF and MTTR, finite buffers block upstream stations, and defects return to their originating station before an S5 retest. The clock represents working minutes only.

`src/scenarios.py` applies the approved A through G transformations and runs common-seed replications. `src/validation.py`, `src/oee.py`, and `src/costs.py` calculate independent validation and decision metrics from the model and saved scenario results.

## Data and assumptions

Only the aircraft-rate transition, 42 to 47 aircraft per month, is a public Boeing 10-Q demand anchor. The line, tasks, times, MTBF, MTTR, rework rates, buffers, staffing, inventory, and costs are synthetic project inputs.

The committed datasets use:

- 21 working days per month.
- Two shifts of 7.5 net hours per shift, or 315 working hours per month.
- Four distribution panels per aircraft.
- 168 panels per month at 42 aircraft and 188 at 47.
- Lognormal task times with task means and standard deviations.
- Fixed kit release in the base simulation and Poisson release for the M/M/1 validation model.
- A 12-month warm-up followed by a 12-month measurement window in the pilot and scenario runs.
- 30 scenario replications and common seeds across scenarios.
- Illustrative USD intervention costs amortized over 24 months.

The line loader rejects duplicate IDs, unknown references, cyclic precedence, precedence placed after a later station, empty stations, invalid times or rates, and missing or mismatched buffer capacities. This validates structure, not the realism of the synthetic values.

`data/raw/` is reserved for local raw inputs and is not committed. Proven public source details and synthetic dataset licensing are recorded in `data/README.md`.

## Determinism and human validation

A fixed seed should produce identical model results. Scenario runs use the same seed sequence for every scenario so changes can be compared as paired replications. Report generators are tested against committed JSON and Markdown outputs.

AI-assisted work proposed and drafted code and data. Human validation approved the line inputs, modeling choices, S3 MTBF calibration, warm-up, scenarios, costs, OEE definition, future-state values, and A3 recommendation. The repository does not currently identify every individual author or approver beyond the Stephany Alves and Claude attribution visible in existing documentation.

## Tests and checks

Run:

```bash
ruff check .
ruff format .
pytest
```

CI uses Python 3.12 and runs:

```bash
pip install -r requirements.txt
ruff check .
ruff format --check .
pytest
```

The test suite checks simulation capacity, blocking, failures, rework routing, deterministic seeds, station state accounting, balancing, scenario transformations, confidence intervals, M/M/1 closed-form values, Little's Law, and consistency between generated reports and committed README or JSON data.

## Results and limitations

Scenario results are simulated estimates with 95% confidence intervals. The overtime alternative is an estimate based on available line hours and the overtime rate, not a separate simulation run. Intervention costs are estimates, not quotes.

Limitations include:

- The manufacturing line is fictional and has no plant measurement trace.
- Task distributions, MTBF, MTTR, rework, inventory, and costs are synthetic.
- S3 MTBF was calibrated against the 42-aircraft starting condition after a model correction.
- Failures are time-based and rework is assumed to succeed on the first repeat.
- Supplier shortages, detailed labor scheduling, materials constraints, calendar shifts, and real overtime rules are excluded.
- Little's Law does not close at 47 aircraft because WIP continues to grow in the unstable current line.
