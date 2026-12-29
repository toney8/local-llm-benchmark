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

## 2026-12-19：Muse Glimmer 1.5

- Meta 12 月 18 日发布。30B 稠密模型，结构与 Glimmer 1 相同。用户同意下载 MLX 官方 INT4 转换版、官方 GGUF 和 4-bit DFlash2 Draft（约 34 GB），并把 oMLX 升级到 0.8.7。
- 测速（`scripts/tune_speed.py`）：MLX 原生 13 tok/s；+F16+DFlash 18.6；块大小 4 为 16.3、8 为 18.3；llama.cpp b13526 + 官方 GGUF + DFlash（n-max 15）11.1 tok/s，Prefill 97–119 tok/s，Draft 接受率 15%。用后已删除 llama.cpp。
- 正式运行：离线 10/10 写完，L1 10、L2 0；联网 5/5 写完（8.5–12.2 分钟，没有超时），L1 3、L2 3、L3 0。两次联网 L1 不通过：t02 1 月 3 日停在 Palm Springs，t04 1 月 4 日才回到洛杉矶，说明却写按 1 月 3 日抵达。
- 新增地点别名“基里卡胡阿”（Chiricahua）。

## 2026-12-29：NemoChonk Nano 95B-A7B（IQ3_XXS）

- 用户已下载并运行，目的：能否取代 Qwen4。独立的 splash-m1 1.9.3-m1-pr217-nano（端口 8001，DFlash2 Draft，128K 上下文），服务报告的 ID 是 `local/mistral-5-nano:IQ3_XXS`。
- 这个服务忽略 `thinking_budget`（实测想到服务默认的 4096），认 `thinking_token_budget`。在模型配置里换字段后，实测停在 2048。medium 思考档映射为 high。
- 离线 10/10 写完：L1 7、L2 1（t09）、L3 0；中位误差 25.4 分钟。联网 3/5 写完：L1 3、L2 3、L3 0；中位误差 12.1 分钟。t02、t03 用完 Hermes 的 50 次搜索上限仍在调用工具，没有行程。
- 速度：答案生成离线 49.5、联网约 45 tok/s；联网 Prefill 中位数 545（441–622，28 次调用）tok/s。
- 封路：t05 明确写出 SR-89A 封闭并避开；t04 只写“若仍关闭则改走”，不算；t01 没提。
- 新增地点 Portal（亚利桑那）和别名“佩特里菲德森林”。“朱树树”不是 Joshua Tree 的译名，不加。Google 请求 9 次，累计 89 次。
