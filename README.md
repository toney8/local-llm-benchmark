# Local LLM road-trip benchmark

Can the models that run on an everyday laptop plan a real multi-day road trip, with drive times you can trust? And does web search fix the drive times?

One prompt, many runs, scored by code against map data. It follows up on [7 LLMs, one road trip, zero correct plans](https://toney.pro/notes/local-models-itinerary-test.html), which ran most setups once. This version repeats every setup and checks every driving day.

Results: `results/report/v1.1/report.md`. Version 1.1 scores the v1.0 runs again with corrected reference times; the v1.0 report is kept next to it.

## What is measured

The prompt asks for a trip of up to 14 days from Los Angeles over the winter holidays: six parks, at most 5 hours of driving a day, back by January 3, one table row per day. Texts are in `prompts/`.

| Group | What it answers | Runs per local model | Runs per cloud model |
|---|---|---|---|
| `offline_zh` | What the model knows by itself | 10 | 5 |
| `online_zh` | Whether web search fixes it | 5 | 5 |
| `offline_en` | Whether the prompt language matters (two models) | 10 | – |

Every run goes through [Hermes Agent](https://github.com/NousResearch/hermes-agent) in a fresh container, pinned by digest. Offline runs get no tools at all. Online runs get web search and page reading, nothing else.

Same limits for every model: temperature 1.0, top-p 0.95, top-k 20, up to 2,048 thinking tokens, up to 6,144 output tokens per call, tool results cut at 4,096 tokens. All of it is in `configs/benchmark.yaml`.

## How a plan is scored

Three levels, each including the one before. The rules are in `configs/rubric.yaml` and were fixed before the formal runs.

1. **Follows the rules**: leaves on December 21, back by January 3, all six parks, every day listed, right weekdays, all columns filled.
2. **Drivable**: real driving time is 5 hours or less every day, detours included.
3. **Drive times right**: every claimed time is within 30 minutes of the real one. A range counts as its midpoint.

There is no combined score. Plan quality, drive-time accuracy and speed are reported separately.

Details that matter:

- A park named only in a day's plans counts as a detour that day. It counts towards the 5 hours; the claimed time is compared with the route as written or with the detour, whichever is closer.
- If a day starts somewhere other than where the last one ended or where the group slept, the missing drive is added.
- A place the code does not recognise makes that day "undecided". It is never counted as a pass, and is listed for a person to judge.
- If an answer holds several tables, the one with the most days counts; on a tie, the first.
- A wrong plan is a valid result and is never rerun. An empty or cut-off answer is a failure and is kept and reported. An online run that ends without a plan counts against the model. A reply that the server breaks off (no finish reason) or refuses is a transport failure: it is rerun and never counts for or against the model.

**Real driving time** comes from OpenStreetMap data through Valhalla, without live traffic. Roads closed on the trip dates are listed in `datasets/closures.yaml` and avoided. On 18 legs from the original article it differed from Google Maps by 17 minutes on average. Days close to a limit are checked again with the Google Routes API, as far as a small request budget goes; only the yes/no verdict is kept, as Google's terms do not allow storing its durations.

## Run it yourself

You need Docker, [uv](https://docs.astral.sh/uv/), and a model server with an OpenAI-compatible API. Tested on macOS with Apple silicon and oMLX. Windows and Linux: not tested.

```sh
git clone <this repo> && cd local-llm-benchmark
docker pull nousresearch/hermes-agent@sha256:46cb0bc70cdcbacd875b6594c28bc57c71b802fb8858742f2661cdc2405268d2
```

1. Put your server's address in `configs/server.yaml`. Use `kind: openai` for anything other than oMLX.
2. If it needs a key, set it in the environment variable named there, for example `export OMLX_API_KEY=...`.
3. Check the setup, then run:

```sh
./bench doctor                  # Docker, keys, server
./bench run my-model --quick    # 3 offline runs, a preview
./bench run my-model            # all runs; run it again to resume after a stop
./bench score                   # CSV files, charts and the report
```

`my-model` can be any model id your server lists. The first step is always one pilot run. If it takes more than 8 minutes the offline runs are cut to 5, and above 10 minutes the model is skipped.

### Add a model

For special settings, copy a file in `configs/models/` and give it the name of its `id`. For oMLX, `omlx_settings` are applied before the runs and put back afterwards; after a crash, `./bench restore` does it. Move a file from `configs/models/disabled/` up one folder to enable it. Nothing is downloaded by `./bench`; `scripts/download_models.py` fetches the v1.0 models (about 135 GB, without the two Qwen4 models and their draft).

### Other commands

```sh
./bench show <result.json>      # score one saved run, day by day
./bench score --google          # also re-check borderline days (GOOGLE_MAPS_API_KEY)
./bench perf                    # engine speed comparison, oMLX only
PYTHONPATH=. uv run python scripts/run_variant.py <model> <tag> --set name=value   # one changed setting, kept apart in results/experiments/
uv run pytest                   # unit tests
```

## Comparing with these results

- Results compare only within one version. Any change to the prompt, scoring, reference times, Hermes image or token limits needs a new version.
- Qwen4-35B-A3B 4-bit is the anchor. Run it again first; if it has moved, so has the setup.
- The web changes, so compare online results only with runs from the same days.
- The prompt is public and may end up in training data. A private hold-out route exists to check for that.
- To share results, open a pull request with the raw files under `results/raw/`. They are scored again and listed separately.

## Limits

- Ten runs are few. One or two passes more or less does not separate two models.
- One trip in one region, mostly in Chinese. It says little about other tasks.
- Thinking is capped at 2,048 tokens, as in daily use. Models that like to think longer may do better without the cap.
- Speeds are from one M1 Max with 64 GB. Models use the fastest setup that works for each, so speeds compare setups, not models alone.
- Hermes rotates between free search services, so online runs do not all see the same results.

## Layout

```
configs/      benchmark, scoring, server and model settings
prompts/      the exact prompts
datasets/     places (OpenStreetMap coordinates) and reference driving times
benchmark/    the code
research/     run logs (in Chinese) and the limits shown in the report
results/      raw runs, processed tables, charts and report
```

## License

MIT, see `LICENSE`. The places and driving times in `datasets/` derive from OpenStreetMap: map data © OpenStreetMap contributors, ODbL.
