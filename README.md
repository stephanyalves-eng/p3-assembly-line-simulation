# Project title

Technical design and backlog map: [docs/BLUEPRINT.md](docs/BLUEPRINT.md).

## Business question

## Result

## Data

The line is fictional and illustrative: an electrical distribution panel, 4 per aircraft, so demand rises from 168 to 188 panels per month when the aircraft rate goes from 42 to 47 (the public anchor). [data/line_definition.yaml](data/line_definition.yaml) holds 25 tasks with times and precedence, and 5 stations with MTBF, MTTR and rework rates; sources and assumptions are in [data/README.md](data/README.md).

Current balance (mean minutes per panel, checked in `tests/test_line.py`):

| Station | Work content | Availability (MTBF / (MTBF + MTTR)) |
|---|---|---|
| S1 Enclosure and busbar | 80 | 99.2% |
| S2 Component mounting | 88 | 98.4% |
| S3 Main harness and crimping | 104 | 95.2% |
| S4 Secondary harness and torque | 98 | 97.6% |
| S5 Test and final inspection | 87 | 97.4% |
| Total | 457 | |

## Method

## Limitations

## How to run

```bash
python -m venv .venv
source .venv/Scripts/activate   # Windows Git Bash; use .venv/bin/activate on macOS/Linux
pip install -r requirements.txt
nbstripout --install            # once per clone: strips notebook outputs on commit
```

Before committing:

```bash
ruff check .
ruff format .
pytest
```

## How AI was used
