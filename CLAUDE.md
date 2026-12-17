# Working on this repo

See README.md for the method. `./bench --help` lists the commands; run `uv run pytest` after every change.

## Rules

- Never edit or delete anything in `results/raw/`. New analysis goes into `results/processed/`.
- Never invent results, drive times or coordinates. Coordinates come from `scripts/geocode_places.py`, times from `benchmark/routes.py`.
- A change to `prompts/`, `configs/rubric.yaml`, the `hermes`, `generation` or `tool_result_tokens` settings, or the reference times needs a new benchmark version. Adding place aliases does not.
- Never store or print Google durations; only verdicts. Keep within 100 requests a day and 200 in total.
- Keys come from the environment or the macOS keychain. Never write them to a file or a log.
- One large model in memory at a time. Do not download or delete model weights without asking.
- `private/`, `results/work/` and `results/web/` stay out of git.

## How a run works

`cli.py` → `runner.model_ready` (loads the model in oMLX, applies settings, restores them) → `runner.attempt` → `hermes.run_hermes` (fresh container) → `proxy.RecordingProxy` (pins the limits, records every call) → model server. `score.py` reads the raw files and uses `parser.py`, `places.py`, `routes.py` and `evaluator.py`.
