"""Charts (PNG) and the Markdown report. Every number comes from the processed files."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from .config import ROOT, Benchmark, Model  # noqa: E402

INK, MUTED, GRID, SURFACE = "#191919", "#666666", "#e6e6e6", "#ffffff"
BLUE, ORANGE, LIGHT_BLUE = "#257de0", "#f47230", "#b6d5f8"   # validated categorical slots 1 and 2, blue ramp step 150
plt.rcParams.update({
    "font.family": "sans-serif", "font.size": 10, "axes.edgecolor": GRID, "axes.labelcolor": MUTED, "text.color": INK,
    "xtick.color": MUTED, "ytick.color": INK, "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 1, "axes.axisbelow": True, "figure.facecolor": SURFACE,
    "axes.titlesize": 11, "axes.titleweight": "bold", "axes.titlelocation": "left", "ytick.left": False, "xtick.bottom": False})
GROUPS = {"offline_zh": "Chinese prompt, offline", "offline_en": "English prompt, offline", "online_zh": "Chinese prompt, web search"}


def _save(fig, path: Path, note: str) -> str:
    fig.text(0.01, 0.005, note, fontsize=8, color=MUTED, ha="left", va="bottom")
    fig.savefig(path, dpi=160, bbox_inches="tight", pad_inches=0.25)
    plt.close(fig)
    return path.name


def chart_levels(summary: list[dict[str, Any]], names: dict[str, str], group: str, out: Path, note: str) -> str | None:
    rows = [s for s in summary if s["group"] == group and s["finished"]]
    if not rows:
        return None
    fig, axes = plt.subplots(1, 3, figsize=(11, 0.42 * len(rows) + 1.7), sharey=True)
    titles = ("Follows every written rule", "… and drives 5 h a day or less", "… and every drive time within 30 min")
    for ax, level, title in zip(axes, ("level1", "level2", "level3"), titles):
        for y, s in enumerate(rows):
            v, n = s[level], s["finished"]
            share = v["pass"] / n
            ax.barh(y, share, height=0.5, color=BLUE)
            ax.barh(y, v["pending"] / n, left=share + (0.006 if share else 0), height=0.5, color=LIGHT_BLUE)
            ax.text(share + v["pending"] / n + 0.03, y, f"{v['pass']}/{n}", va="center", fontsize=9)
        ax.set(xlim=(0, 1.18), title=title)
        ax.set_xticks([0, 0.5, 1], ["0%", "50%", "100%"])
        ax.grid(axis="y", visible=False)
    axes[0].set_yticks(range(len(rows)), [names[s["model"]] for s in rows])
    axes[0].invert_yaxis()
    if any(s[k]["pending"] for s in rows for k in ("level1", "level2", "level3")):
        fig.legend([plt.Rectangle((0, 0), 1, 1, color=c) for c in (BLUE, LIGHT_BLUE)], ["passes", "undecided (needs a map check)"],
                   loc="upper right", ncol=2, frameon=False, fontsize=9, bbox_to_anchor=(0.99, 1.06))
    fig.tight_layout(rect=(0, 0.06, 1, 0.97))
    return _save(fig, out / f"levels_{group}.png", note)


def chart_claims(days: list[dict[str, Any]], names: dict[str, str], group: str, out: Path, note: str) -> str | None:
    models = [m for m in names if any(d["model"] == m and d["group"] == group and d["error_min"] is not None for d in days)]
    if not models:
        return None
    cols = min(4, len(models))
    rows = -(-len(models) // cols)
    fig, axes = plt.subplots(rows, cols, figsize=(2.9 * cols, 2.9 * rows + 0.5), sharex=True, sharey=True, squeeze=False)
    points = [d for d in days if d["group"] == group and d["error_min"] is not None]
    top = max(6.0, max(max(d["claimed_min"], d["claimed_min"] - d["error_min"]) for d in points) / 60) + 0.5
    for i, ax in enumerate(axes.flat):
        if i >= len(models):
            ax.set_visible(False)
            continue
        mine = [d for d in points if d["model"] == models[i]]
        ax.fill_between([0, top], [-0.5, top - 0.5], [0.5, top + 0.5], color=GRID, linewidth=0)
        ax.plot([0, top], [0, top], color=MUTED, linewidth=1)
        ax.scatter([(d["claimed_min"] - d["error_min"]) / 60 for d in mine], [d["claimed_min"] / 60 for d in mine],
                   s=30, color=BLUE, edgecolors=SURFACE, linewidths=0.8, alpha=0.85)
        ticks = range(0, int(top) + 1, 2)
        ax.set(xlim=(0, top), ylim=(0, top), title=names[models[i]], xticks=ticks, yticks=ticks)
        ax.set_aspect("equal")
    fig.supxlabel("Real driving time that day, hours", fontsize=10, color=MUTED, y=0.05)
    fig.supylabel("What the model said, hours", fontsize=10, color=MUTED)
    fig.tight_layout(rect=(0.01, 0.06, 1, 1))
    return _save(fig, out / f"claims_{group}.png", f"Below the line: understated. Grey band: within 30 min. {note}")


def chart_web(summary: list[dict[str, Any]], names: dict[str, str], out: Path, note: str) -> str | None:
    by = {(s["model"], s["group"]): s["accuracy"]["mae"] for s in summary}
    rows = [m for m in names if by.get((m, "offline_zh")) is not None and by.get((m, "online_zh")) is not None]
    if not rows:
        return None
    fig, ax = plt.subplots(figsize=(8, 0.42 * len(rows) + 1.6))
    for y, m in enumerate(rows):
        a, b = by[m, "offline_zh"], by[m, "online_zh"]
        ax.plot([a, b], [y, y], color=GRID, linewidth=3, zorder=1)
        ax.scatter([a], [y], s=70, color=BLUE, edgecolors=SURFACE, linewidths=1.5, zorder=3, label="offline" if y == 0 else None)
        ax.scatter([b], [y], s=70, color=ORANGE, edgecolors=SURFACE, linewidths=1.5, zorder=3, label="with web search" if y == 0 else None)
    ax.set_yticks(range(len(rows)), [names[m] for m in rows])
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)
    ax.set_xlim(0, ax.get_xlim()[1] * 1.04)
    ax.set_ylim(len(rows) - 0.5, -0.5)
    ax.set(xlabel="Average error per driving day, minutes", title="Does web search fix the drive times?")
    ax.legend(frameon=False, loc="upper left", bbox_to_anchor=(1.0, 1.0))
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    return _save(fig, out / "web.png", note)


def chart_time(trials: list[dict[str, Any]], names: dict[str, str], out: Path, note: str) -> str | None:
    rows = [m for m in names if any(t["model"] == m and t["group"] == "offline_zh" and t["status"] == "success" for t in trials)]
    if not rows:
        return None
    fig, ax = plt.subplots(figsize=(8, 0.42 * len(rows) + 1.6))
    for y, m in enumerate(rows):
        v = sorted(t["model_s"] for t in trials if t["model"] == m and t["group"] == "offline_zh" and t["status"] == "success")
        ax.scatter(v, [y] * len(v), s=40, color=BLUE, edgecolors=SURFACE, linewidths=1, alpha=0.8, zorder=3)
    ax.set_yticks(range(len(rows)), [names[m] for m in rows])
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)
    ax.set_xlim(left=0)
    ax.set_ylim(len(rows) - 0.5, -0.5)
    ax.set(xlabel="Seconds for the whole answer (one dot per run, model loading excluded)", title="How long one plan takes, offline")
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    return _save(fig, out / "time.png", note)


def chart_perf(perf: dict[str, Any], out: Path) -> str | None:
    setups = {"native_f16": ("oMLX native, F16, no draft", BLUE), "splash_dflash2": ("Splash + DFlash2", ORANGE)}
    setups = {s: v for s, v in setups.items()
              if all(f"{s}/{g}" in perf.get("combos", {}) for g in ("offline_zh", "offline_en"))}
    if len(setups) < 2:
        return None
    step = 0.75 / len(setups)
    fig, axes = plt.subplots(1, 2, figsize=(10, 2.9), sharey=True)
    for ax, key, title in zip(axes, ("total_s", "output_tokens_per_s"), ("Whole answer, seconds", "Generation speed, tokens per second")):
        for gi, group in enumerate(("offline_zh", "offline_en")):
            for si, (setup, (label, color)) in enumerate(setups.items()):
                s = perf["combos"][f"{setup}/{group}"]["stats"][key]
                y = gi + (si - (len(setups) - 1) / 2) * step
                ax.barh(y, s["mean"], height=step * 0.9, color=color, label=label if gi == 0 else None)
                ax.text(s["mean"], y, f"  {s['mean']:.0f}", va="center", fontsize=9)
        ax.set_title(title)
        ax.grid(axis="y", visible=False)
        ax.margins(x=0.12)
    axes[0].set_yticks([0, 1], ["Chinese prompt", "English prompt"])
    axes[0].invert_yaxis()
    fig.legend(*axes[0].get_legend_handles_labels(), frameon=False, ncol=3, loc="upper right", bbox_to_anchor=(0.99, 1.1))
    fig.tight_layout(rect=(0, 0.06, 1, 0.98))
    return _save(fig, out / "performance.png", "Mean of 5 runs after one warm-up; prompt cache avoided.")


def _n(v: float | None, digits: int = 0, sign: bool = False) -> str:
    return "—" if v is None else f"{v:{'+' if sign else ''}.{digits}f}"


def _pct(v: float | None) -> str:
    return "—" if v is None else f"{v * 100:.0f}%"


def _level(v: dict[str, Any]) -> str:
    return f"{v['pass']}/{v['n']}" + (f"（另 {v['pending']} 待核对）" if v["pending"] else "")


def write_report(bench: Benchmark, models: dict[str, Model], data: dict[str, Any], results: Path = ROOT / "results",
                 label: str = "正式测试") -> Path:
    out = results / "report" / f"v{bench.version}"
    out.mkdir(parents=True, exist_ok=True)
    names = {m.id: m.name for m in models.values()}
    note = f"Benchmark v{bench.version}" + ("" if label == "正式测试" else " — pilot data, 1 run per model")
    summary, trials = data["summary"], data["trials"]
    charts = {**{f"levels_{g}": chart_levels(summary, names, g, out, f"{note}. {GROUPS[g]}.") for g in bench.groups}, "web": chart_web(summary, names, out, note),
              "time": chart_time(trials, names, out, note),
              **{f"claims_{g}": chart_claims(data["days"], names, g, out, note) for g in bench.groups}}
    perf_files = sorted((results / "performance" / f"v{bench.runs_version}").glob("*.json"))
    perf = json.loads(perf_files[0].read_text(encoding="utf-8")) if perf_files else {}
    charts["performance"] = chart_perf(perf, out)

    def image(key: str, alt: str) -> list[str]:
        return [f"![{alt}]({charts[key]})", ""] if charts.get(key) else []

    done, plan = sum(s["finished"] for s in summary), sum(s["planned"] for s in summary)
    lines = [f"# 本地模型自驾规划测试 v{bench.version}：{label}", "",
             f"计划 {plan} 次，完成 {done} 次。", "",
             "计分方法见 README。三个等级逐级包含：**守规则** → **每天实际驾驶 ≤5 小时** → **每天车程误差 ≤30 分钟**。"
             "没写出行程的运行计入分母。样本小，差一两次不代表模型有差别；“待核对”指还没法判定，不算通过。", ""]
    caveats = ROOT / "research" / f"caveats-v{bench.version}.md"
    if label == "正式测试" and caveats.exists():
        lines += ["## 看结果前要知道的", "", caveats.read_text(encoding="utf-8").strip(), ""]
    for group, title in (("offline_zh", "不联网（中文）"), ("online_zh", "联网搜索（中文）"), ("offline_en", "不联网（英文对照）")):
        rows = [s for s in summary if s["group"] == group and s["statuses"]]
        if not rows:
            continue
        lines += [f"## {title}", "", "| 模型 | 完成/计划 | 守规则 | ≤5 小时 | 车程也准 | 平均误差（分钟） | 中位误差 | 平均偏差 | 长途少报超过 30 分钟 |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for s in rows:
            a = s["accuracy"]
            lines.append(f"| {names[s['model']]} | {s['finished']}/{s['planned']} | {_level(s['level1'])} | {_level(s['level2'])} | {_level(s['level3'])} | "
                         f"{_n(a['mae'])} | {_n(a['median_abs_error'])} | {_n(a['mean_signed_error'], 0, True)} | "
                         f"{_pct(a['long_days_under_by_more_than_tolerance'])}（{a['long_days']} 天） |")
        lines += ["", "平均偏差为负表示说少了。“长途”指实际驾驶 ≥4 小时的日子。", ""]
        lines += image(f"levels_{group}", "三个等级的通过次数")
        lines += image(f"claims_{group}", "模型说的车程与实际车程")
    lines += ["## 联网有没有修好车程", "", *image("web", "联网与不联网的平均误差")]
    lines += ["## 速度", "", "| 模型 | 分组 | 整个回答（秒，均值） | 最短–最长 | 首字（秒） | 生成速度（token/秒） | 思考用满上限 | 搜索次数 |", "|---|---|---|---|---|---|---|---|"]
    for s in (s for s in summary if s["answered"]):
        t = s["model_s"]
        lines.append(f"| {names[s['model']]} | {s['group']} | {_n(t['mean'])} | {_n(t['min'])}–{_n(t['max'])} | {_n(s['ttft_s']['mean'], 1)} | "
                     f"{_n(s['tokens_per_s']['mean'])} | {_pct(s['thinking_budget_hit_rate'])} | {_n(s['searches']['mean'], 1)} |")
    lines += ["", "不含模型加载和容器启动。Gemini 隐藏思考过程，无法算生成速度。", "", *image("time", "每次回答用时")]
    if perf:
        lines += ["### 引擎对比：" + perf["model"]["name"], "", "| 设置 | 总时间（秒） | 首字（秒） | 生成速度 | 思考部分 | 回答部分 |", "|---|---|---|---|---|---|"]
        for combo, c in perf["combos"].items():
            st = c["stats"]
            lines.append(f"| {combo} | {_n(st['total_s']['mean'], 1)} ± {_n(st['total_s']['sd'], 1)} | {_n(st['ttft_s']['mean'], 1)} | "
                         + " | ".join(_n(st[k]["mean"], 1) for k in ("output_tokens_per_s", "thinking_tokens_per_s", "answer_tokens_per_s")) + " |")
        lines += [f"\n{c['note']}" for k, c in perf["combos"].items() if c.get("note") and k.endswith("zh")]
        lines += ["", *image("performance", "各引擎设置的速度")]
    failed = [t for t in trials if t["status"] not in ("success",)]
    lines += ["## 失败与重跑", "", *([f"- `{t['run_id']}`：{t['status']}，{t['reason']}" for t in failed] or ["没有。"]), "",
              "## 每次运行", "", "| 运行 | 守规则 | ≤5 小时 | 车程也准 | 平均误差 | 未通过的规则 |", "|---|---|---|---|---|---|"]
    lines += [f"| {t['run_id']} | {t['level1']} | {t['level2']} | {t['level3']} | {_n(t['mae_min'])} | {t['failed_checks'] or ''} |"
              for t in trials if t["status"] == "success"]
    if data["unknown_places"]:
        lines += ["", "## 没认出的地名", "", "可能是少见译名，也可能是编的，需人工判断；相关日子记为待核对。", "",
                  "、".join(f"{p}（{n}）" for p, n in data["unknown_places"])]
    lines += ["", "## 数据来源", "", "车程：OpenStreetMap 数据（ODbL），Valhalla 计算，不含实时路况。接近界线的日子用 Google Routes API 复核，只保留是否超限的结论。", ""]
    path = out / "report.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
