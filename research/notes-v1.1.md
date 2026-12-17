# v1.1 记录（2026-12-17）

- 起因：抽查 Gemini 4 Carbon 时发现它写了 SR-89A 封闭。亚利桑那交通部和当地网站证实：2026 年 11 月洪水后 Sedona–Flagstaff 的上段封闭，没有重开日期。Valhalla 仍走这段路，少算约 20 分钟。
- 改动只有参考车程：`datasets/closures.yaml` 列出封闭点，`scripts/apply_closures.py` 重算全部已存路段，22 段改为绕行。joshua_tree>sedona 今天的结果不同，但与封路无关，保留原值。
- 提示词、限制、等级标准不变，沿用 v1.0 的原始运行（`runs_version`）。v1.0 的结果和报告原样保留，git 标签 `v1.0`。
- 结果：L1、L2 全部不变。L3 只有一处变化：Hydrogen offline_zh t05 由通过改为不通过（2/5 → 1/5）。没有待核对的等级。
- Google 判定本来就会绕行（单独验证过），所以旧判定继续有效。累计 78 次请求。
