# v1.1 记录（2026-12-17）

- 起因：抽查 Gemini 4 Carbon 时发现它写了 SR-89A 封闭。亚利桑那交通部和当地网站证实：2026 年 11 月洪水后 Sedona–Flagstaff 的上段封闭，没有重开日期。Valhalla 仍走这段路，少算约 20 分钟。
- 改动只有参考车程：`datasets/closures.yaml` 列出封闭点，`scripts/apply_closures.py` 重算全部已存路段，22 段改为绕行。joshua_tree>sedona 今天的结果不同，但与封路无关，保留原值。
- 提示词、限制、等级标准不变，沿用 v1.0 的原始运行（`runs_version`）。v1.0 的结果和报告原样保留，git 标签 `v1.0`。
- 结果：L1、L2 全部不变。L3 只有一处变化：Hydrogen offline_zh t05 由通过改为不通过（2/5 → 1/5）。没有待核对的等级。
- Google 判定本来就会绕行（单独验证过），所以旧判定继续有效。累计 78 次请求。

## 云模型速度（从 v1.0 原始计时计算）

- 答案生成速度 =（可见输出 token）÷（总时间 − 首字时间），只算可见输出 ≥300 token 的调用，取中位数（范围，次数）：Carbon 81（73–91，10）、Neon 150（134–170，10）、Hydrogen 248（198–313，9）、Flash Lite 376（325–419，10）tok/s。分块返回时首块可能含多个 token，数字可能略偏高。
- Prefill 不能直接测：首字时间混着网络、排队、读入和隐藏的思考。只能给下限，即单次调用里（未缓存输入 ÷ 首字时间）的最高值：Carbon 3,565、Neon 3,152、Hydrogen 2,841、Flash Lite 6,380 tok/s。
- Hydrogen 和 Flash Lite 用免费层，Carbon 和 Neon 用付费层。
- Prefill 粗略估计：`scripts/cloud_prefill.py`（中位数回归 + 2,000 次重抽样）。每 1,000 个未缓存 token 的首字延迟，最佳估计（95% 区间）：Carbon 0.060 秒（−0.020–0.220）、Neon 0.105（−0.130–0.324）、Hydrogen 0.140（−2.0–1.4，不可用）、Flash Lite 0.008（−0.021–0.020）。区间都包含 0，所以没有速度上限。
