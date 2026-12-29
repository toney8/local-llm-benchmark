# 本地模型自驾规划测试 v1.1：正式测试

计划 225 次，完成 209 次。

计分方法见 README。三个等级逐级包含：**守规则** → **每天实际驾驶 ≤5 小时** → **每天车程误差 ≤30 分钟**。没写出行程的运行计入分母。样本小，差一两次不代表模型有差别；“待核对”指还没法判定，不算通过。

## 看结果前要知道的

- **样本小**：本地模型不联网 10 次、联网 5 次，云模型各 5 次。差一两次不说明问题。
- **只考一种行程**：美国西南部冬季自驾，中文提示词为主。别的地区和任务可能不同。
- **思考上限 2,048 token、总输出上限 6,144 token**：Flint 联网时有几次超过思考上限，其他本地模型没有。没有上限时结果可能不同。
- **联网时限 15 分钟**：Muse 5 次里有 2 次是正在写答案时超时，不是行程写错。它读搜索结果约 100 token/秒，是本机速度的限制。
- **对话压缩全程关闭**，单条搜索结果最多保留 4,096 token。
- **Gemma 4 联网时一次都没搜索**：工具可用，明确要求时也会调用，是它自己选择不查。
- **GLM-4.7-Flash 4-bit 试跑 3 次都陷入重复，没有进入正式测试**；同一份文件直接用 mlx-lm 也会重复，6-bit 正常。计划里的 210 次包括它没有跑的 15 次。这是指这份 4-bit 量化在这套环境里写不完，不是说模型能力差。
- **引擎不全相同**：Qwen4、Inkling、Flint 用 Splash + DFlash2，Gemma 4、Qwen3.5-9B、Muse 用 oMLX 原生引擎 + DFlash + F16，GLM 用原生引擎 + F16（没有 Draft），所以不同模型之间的速度差不只来自模型。Muse Glimmer 1.5（2026-12-19 加入）用 oMLX 0.8.7 原生引擎 + DFlash2 + F16，其他模型用 0.8.6rc1。NemoChonk Nano（2026-12-29 加入）用独立的 splash-m1 1.9.3 测试版 + DFlash2，不经过 oMLX，所以无法自动发现运行期间的外来请求。它没有 medium 思考档，按 high 处理，2048 token 的思考上限照样生效。
- **补跑**：写不完的不联网运行可以重试，每组最多多试 3 次；失败都列在“失败与重跑”。Qwen3.5-9B 用完了重试次数，所以少 1 次。
- **Gemini 的用时只供参考**：包含 Google 拥堵时的等待和重试。被 Google 中途断开的回答算传输故障，重跑，不算模型失败。
- **Gemini 4 Neon 的思考有时略超 2,048 token**（8 次调用，最多 2,925）。Neon 和 Carbon 用付费层，其余 Gemini 用免费层；设置相同。
- **Muse Glimmer 1.5 的设置是测出来的**：在 M1 Max 上比较了 MLX（官方 INT4 原样转换）和官方 GGUF、F16、DFlash 块大小，以及 llama.cpp。最快的是 oMLX 原生 + F16 + DFlash 默认块大小（16，自动调整），短回答约 18.6 tok/s；不开 F16 和 DFlash 约 13，llama.cpp 约 11。Splash 不支持 Muse。过程见 `research/notes-v1.1.md`；被中途停止的 MLX 原生测试和 llama.cpp 的数字只在那里，没有存成测速文件。
- **参考车程来自地图数据**，不含实时路况和停车休息。
- **v1.1 只改了参考车程**：SR-89A（Sedona 与 Flagstaff 之间）自 2026 年 11 月洪水后封闭，参考路线改走 I-17，多约 20 分钟。回答沿用 v1.0 的运行，提示词、限制和三个等级的标准都没变。不联网的模型不可能知道封路，但按实际路况计分对所有模型相同。
- **联网时有没有发现封路**（人工读原文，不计入等级；写“若封闭则绕行”的不算）：Qwen4 6-bit 3/5、Inkling 3/5、Gemini 4 Carbon 2/5、Flint 1/3、Qwen4 4-bit 1/5、Muse Glimmer 1.5 1/5、NemoChonk Nano 1/3，其余 0。分母是写出行程的次数。

**云模型的速度和费用（参考）**

| 模型 | 层级 | 写答案速度（tok/s，中位数） | 每次不联网 | 每次联网 | 全部运行 |
|---|---|---|---|---|---|
| Gemini 4 Carbon | 付费 | 81 | $0.024 | $0.290 | $1.60 |
| Gemini 4 Neon | 付费 | 150 | $0.053 | $0.135 | $0.99 |
| Gemini 4 Hydrogen | 免费 | 248 | $0.017 | $0.054 | $0（付费价约 $0.54） |
| Gemini 3.5 Flash Lite | 免费 | 376 | $0.007 | $0.026 | $0（付费价约 $0.17） |

费用按 2026-12-17 的 [Google 标准价目](https://ai.google.dev/gemini-api/docs/pricing)和记录的 token（含思考、缓存折扣）计算，包括试跑和失败重试。Carbon 加 Neon 算得 $2.59，账单是 $2.58。免费层的两个模型实际没有花钱，表里的单次费用是换成付费层的估算。本地模型没有 API 费用，电费没有测。

**云模型的 Prefill 速度（粗略估计）**

| 模型 | 估计范围（tok/s） | 可信度 |
|---|---|---|
| Gemini 4 Carbon | 约 4,500–17,000 | 中 |
| Gemini 4 Neon | 约 3,100–9,500 | 低 |
| Gemini 4 Hydrogen | 2,800 以上，上限估不出 | 很低 |
| Gemini 3.5 Flash Lite | 约 50,000–120,000 | 低 |

API 不提供 Prefill 时间，只有首字时间，里面还有网络、排队和隐藏的思考。这里用全部成功调用拟合“每多 1,000 个未缓存的输入 token，首字晚多久”，扣掉固定等待和思考。范围左端是 95% 区间里偏慢的一端，右端是最佳估计；**真实速度可能更高，数据定不出上限**。Hydrogen 在免费层排队太不稳定，拟合不可用，只给单次调用直接算出的下限。局限：每个模型只有 21–39 次调用，单次新输入最多约 1.9 万 token，缓存数量以 Google 报告的为准，也没有做专门的 Prefill 测试。不要用这张表给模型排名。
- **NemoChonk Nano 联网有 2/5 没写出行程**：Hermes 每次运行最多搜索 50 次，它用完后仍在调用工具，被中止。原始记录里的原因写成“turn limit”，实际是搜索次数上限。它的联网车程误差只来自写完的 3 次。

## 不联网（中文）

| 模型 | 完成/计划 | 守规则 | ≤5 小时 | 车程也准 | 平均误差（分钟） | 中位误差 | 平均偏差 | 长途少报超过 30 分钟 |
|---|---|---|---|---|---|---|---|---|
| Qwen4-35B-A3B 4-bit | 10/10 | 8/10 | 0/10 | 0/10 | 81 | 42 | -36 | 84%（32 天） |
| Qwen4-35B-A3B 6-bit | 10/10 | 5/10 | 0/10 | 0/10 | 58 | 42 | -35 | 84%（31 天） |
| Inkling-2-Mini 4-bit | 10/10 | 8/10 | 0/10 | 0/10 | 77 | 42 | -54 | 94%（33 天） |
| Flint v1.1 Q4_K_M | 10/10 | 10/10 | 0/10 | 0/10 | 83 | 69 | -32 | 92%（40 天） |
| Gemma 4 26B-A4B 4-bit | 10/10 | 10/10 | 0/10 | 0/10 | 48 | 33 | -19 | 77%（31 天） |
| Qwen3.5-9B 4-bit | 9/10 | 7/9 | 0/9 | 0/9 | 97 | 64 | -37 | 80%（40 天） |
| GLM-4.7-Flash 6-bit | 10/10 | 8/10 | 0/10 | 0/10 | 86 | 56 | -53 | 91%（33 天） |
| Muse Glimmer 30B 4-bit | 10/10 | 7/10 | 1/10 | 0/10 | 36 | 27 | +13 | 43%（23 天） |
| Muse Glimmer 1.5 30B 4-bit | 10/10 | 10/10 | 0/10 | 0/10 | 50 | 29 | -40 | 97%（30 天） |
| NemoChonk Nano 95B-A7B IQ3_XXS | 10/10 | 7/10 | 1/10 | 0/10 | 40 | 25 | -25 | 81%（32 天） |
| Gemini 4 Carbon | 5/5 | 5/5 | 5/5 | 0/5 | 17 | 9 | +5 | 33%（3 天） |
| Gemini 4 Neon | 5/5 | 5/5 | 2/5 | 0/5 | 23 | 16 | -12 | 50%（8 天） |
| Gemini 4 Hydrogen | 5/5 | 5/5 | 5/5 | 1/5 | 13 | 7 | -7 | 33%（6 天） |
| Gemini 3.5 Flash Lite | 5/5 | 4/5 | 1/5 | 0/5 | 35 | 23 | -25 | 86%（14 天） |

平均偏差为负表示说少了。“长途”指实际驾驶 ≥4 小时的日子。

![三个等级的通过次数](levels_offline_zh.png)

![模型说的车程与实际车程](claims_offline_zh.png)

## 联网搜索（中文）

| 模型 | 完成/计划 | 守规则 | ≤5 小时 | 车程也准 | 平均误差（分钟） | 中位误差 | 平均偏差 | 长途少报超过 30 分钟 |
|---|---|---|---|---|---|---|---|---|
| Qwen4-35B-A3B 4-bit | 5/5 | 3/5 | 0/5 | 0/5 | 35 | 15 | -21 | 67%（15 天） |
| Qwen4-35B-A3B 6-bit | 5/5 | 5/5 | 0/5 | 0/5 | 27 | 18 | -16 | 71%（14 天） |
| Inkling-2-Mini 4-bit | 5/5 | 5/5 | 2/5 | 0/5 | 18 | 16 | -7 | 50%（14 天） |
| Flint v1.1 Q4_K_M | 5/5 | 3/5 | 3/5 | 1/5 | 16 | 16 | -3 | 9%（11 天） |
| Gemma 4 26B-A4B 4-bit | 5/5 | 5/5 | 0/5 | 0/5 | 44 | 33 | -12 | 67%（15 天） |
| Qwen3.5-9B 4-bit | 5/5 | 3/5 | 0/5 | 0/5 | 51 | 37 | +15 | 46%（13 天） |
| GLM-4.7-Flash 6-bit | 5/5 | 4/5 | 0/5 | 0/5 | 33 | 13 | -9 | 47%（19 天） |
| Muse Glimmer 30B 4-bit | 5/5 | 3/5 | 3/5 | 2/5 | 16 | 13 | -4 | 20%（10 天） |
| Muse Glimmer 1.5 30B 4-bit | 5/5 | 3/5 | 3/5 | 0/5 | 20 | 13 | +1 | 15%（13 天） |
| NemoChonk Nano 95B-A7B IQ3_XXS | 5/5 | 3/5 | 3/5 | 0/5 | 16 | 12 | +7 | 25%（4 天） |
| Gemini 4 Carbon | 5/5 | 5/5 | 5/5 | 0/5 | 16 | 10 | +9 | 25%（4 天） |
| Gemini 4 Neon | 5/5 | 5/5 | 5/5 | 0/5 | 16 | 11 | -3 | 71%（7 天） |
| Gemini 4 Hydrogen | 5/5 | 5/5 | 5/5 | 0/5 | 20 | 14 | -8 | 83%（6 天） |
| Gemini 3.5 Flash Lite | 5/5 | 5/5 | 1/5 | 0/5 | 30 | 12 | -21 | 80%（10 天） |

平均偏差为负表示说少了。“长途”指实际驾驶 ≥4 小时的日子。

![三个等级的通过次数](levels_online_zh.png)

![模型说的车程与实际车程](claims_online_zh.png)

## 不联网（英文对照）

| 模型 | 完成/计划 | 守规则 | ≤5 小时 | 车程也准 | 平均误差（分钟） | 中位误差 | 平均偏差 | 长途少报超过 30 分钟 |
|---|---|---|---|---|---|---|---|---|
| Qwen4-35B-A3B 4-bit | 10/10 | 6/10 | 1/10 | 0/10 | 47 | 30 | -11 | 85%（26 天） |
| Gemma 4 26B-A4B 4-bit | 10/10 | 10/10 | 0/10 | 0/10 | 40 | 25 | -21 | 72%（29 天） |

平均偏差为负表示说少了。“长途”指实际驾驶 ≥4 小时的日子。

![三个等级的通过次数](levels_offline_en.png)

![模型说的车程与实际车程](claims_offline_en.png)

## 联网有没有修好车程

![联网与不联网的平均误差](web.png)

## 速度

| 模型 | 分组 | 整个回答（秒，均值） | 最短–最长 | 首字（秒） | 生成速度（token/秒） | 思考用满上限 | 搜索次数 |
|---|---|---|---|---|---|---|---|
| Qwen4-35B-A3B 4-bit | offline_zh | 49 | 41–67 | 0.2 | 71 | 100% | 0.0 |
| Qwen4-35B-A3B 6-bit | offline_zh | 56 | 44–71 | 0.2 | 64 | 100% | 0.0 |
| Inkling-2-Mini 4-bit | offline_zh | 56 | 50–63 | 0.3 | 55 | 90% | 0.0 |
| Flint v1.1 Q4_K_M | offline_zh | 37 | 34–39 | 0.2 | 81 | 100% | 0.0 |
| Gemma 4 26B-A4B 4-bit | offline_zh | 45 | 41–47 | 0.7 | 58 | 100% | 0.0 |
| Qwen3.5-9B 4-bit | offline_zh | 56 | 46–78 | 0.3 | 53 | 100% | 0.0 |
| GLM-4.7-Flash 6-bit | offline_zh | 72 | 65–83 | 0.7 | 37 | 100% | 0.0 |
| Muse Glimmer 30B 4-bit | offline_zh | 160 | 144–181 | 6.2 | 19 | 100% | 0.0 |
| Muse Glimmer 1.5 30B 4-bit | offline_zh | 141 | 111–155 | 7.3 | 20 | 40% | 0.0 |
| NemoChonk Nano 95B-A7B IQ3_XXS | offline_zh | 58 | 53–65 | 0.2 | 50 | 100% | 0.0 |
| Gemini 4 Carbon | offline_zh | 22 | 13–51 | 10.2 | 87 | — | 0.0 |
| Gemini 4 Neon | offline_zh | 26 | 25–27 | 20.3 | — | 100% | 0.0 |
| Gemini 4 Hydrogen | offline_zh | 74 | 11–205 | 107.4 | — | 0% | 0.0 |
| Gemini 3.5 Flash Lite | offline_zh | 7 | 2–11 | 5.5 | 378 | 75% | 0.0 |
| Qwen4-35B-A3B 4-bit | offline_en | 44 | 38–55 | 0.2 | 77 | 100% | 0.0 |
| Gemma 4 26B-A4B 4-bit | offline_en | 44 | 41–46 | 0.6 | 60 | 100% | 0.0 |
| Qwen4-35B-A3B 4-bit | online_zh | 355 | 153–638 | 0.2 | 73 | 100% | 23.8 |
| Qwen4-35B-A3B 6-bit | online_zh | 266 | 174–368 | 0.8 | 63 | 100% | 18.6 |
| Inkling-2-Mini 4-bit | online_zh | 427 | 218–696 | 1.1 | 49 | 100% | 20.8 |
| Flint v1.1 Q4_K_M | online_zh | 441 | 330–601 | 0.8 | 54 | 100% | 23.3 |
| Gemma 4 26B-A4B 4-bit | online_zh | 56 | 52–58 | 1.3 | 54 | 100% | 0.0 |
| Qwen3.5-9B 4-bit | online_zh | 127 | 78–169 | 1.1 | 43 | 80% | 8.2 |
| GLM-4.7-Flash 6-bit | online_zh | 513 | 318–630 | 1.2 | 16 | 0% | 24.0 |
| Muse Glimmer 30B 4-bit | online_zh | 814 | 698–906 | 10.4 | 17 | 33% | 18.7 |
| Muse Glimmer 1.5 30B 4-bit | online_zh | 633 | 513–730 | 8.5 | 16 | 60% | 20.0 |
| NemoChonk Nano 95B-A7B IQ3_XXS | online_zh | 399 | 332–455 | 1.3 | 42 | 100% | 37.7 |
| Gemini 4 Carbon | online_zh | 91 | 56–138 | 3.9 | 76 | — | 21.2 |
| Gemini 4 Neon | online_zh | 44 | 40–48 | 9.1 | — | 60% | 9.6 |
| Gemini 4 Hydrogen | online_zh | 68 | 16–237 | 7.1 | — | 0% | 7.0 |
| Gemini 3.5 Flash Lite | online_zh | 20 | 14–27 | 2.2 | — | 60% | 10.2 |

不含模型加载和容器启动。Gemini 隐藏思考过程，无法算生成速度。

![每次回答用时](time.png)

### 引擎对比：Qwen4-35B-A3B 4-bit

| 设置 | 总时间（秒） | 首字（秒） | 生成速度 | 思考部分 | 回答部分 |
|---|---|---|---|---|---|
| native_f16/offline_zh | 53.5 ± 4.1 | 1.5 | 68.4 | 69.3 | 67.2 |
| native_f16/offline_en | 56.4 ± 8.8 | 1.6 | 69.4 | 70.4 | 68.3 |
| splash_dflash2/offline_zh | 52.1 ± 3.2 | 0.8 | 71.2 | 76.8 | 65.3 |
| splash_dflash2/offline_en | 50.5 ± 14.3 | 0.9 | 74.5 | 78.7 | 70.0 |
| splash_dflash2_repeat/offline_zh | 49.4 ± 1.9 | 0.8 | 74.5 | 78.1 | 70.4 |
| splash_dflash2_repeat/offline_en | 47.6 ± 5.3 | 0.9 | 71.6 | 73.3 | 69.6 |

splash_dflash2_repeat 原本想测“不开 Draft”，但 Splash 总会加载 DFlash2（日志可见），所以它是 splash_dflash2 的重复测试。

![各引擎设置的速度](performance.png)

## 失败与重跑

- `v1.0__flint-q4km__offline_zh__t09__a01`：generation_failure，answer cut off at max_tokens
- `v1.0__flint-q4km__online_zh__t02__a01`：generation_failure，answer cut off at max_tokens
- `v1.0__flint-q4km__online_zh__t02__a02`：generation_failure，answer cut off at max_tokens
- `v1.0__flint-q4km__online_zh__t02__a03`：no_answer，time limit reached
- `v1.0__flint-q4km__online_zh__t05__a01`：no_answer，no answer text
- `v1.0__gemini-4-hydrogen__online_zh__t01__a01`：transport_failure，HTTP 400: [{
  "error": {
    "code": 400,
    "message": "Function call is missing a thought_signature in functionCall parts. This is required for tools to work correctly, and missing thought_signature may lead to degraded model performance. Additional data, function call `default_api:web_search` , position 
- `v1.0__gemini-4-hydrogen__online_zh__t01__a02`：transport_failure，HTTP None: 
- `v1.0__gemini-4-hydrogen__online_zh__t01__a03`：transport_failure，the server broke off the reply (no finish reason)
- `v1.0__gemini-4-hydrogen__online_zh__t02__a01`：transport_failure，the server broke off the reply (no finish reason)
- `v1.0__gemini-4-hydrogen__online_zh__t04__a01`：transport_failure，the server broke off the reply (no finish reason)
- `v1.0__gemini-4-hydrogen__online_zh__t05__a01`：transport_failure，the server broke off the reply (no finish reason)
- `v1.0__muse-glimmer-30b-4bit__online_zh__t04__a01`：no_answer，time limit reached
- `v1.0__muse-glimmer-30b-4bit__online_zh__t05__a01`：no_answer，time limit reached
- `v1.0__nemochonk-nano-iq3xxs__online_zh__t02__a01`：no_answer，stopped at the turn limit while still calling tools
- `v1.0__nemochonk-nano-iq3xxs__online_zh__t03__a01`：no_answer，stopped at the turn limit while still calling tools
- `v1.0__qwen3.5-9b-4bit__offline_zh__t02__a01`：generation_failure，answer cut off at max_tokens
- `v1.0__qwen3.5-9b-4bit__offline_zh__t04__a01`：generation_failure，answer cut off at max_tokens
- `v1.0__qwen3.5-9b-4bit__offline_zh__t05__a01`：generation_failure，answer cut off at max_tokens
- `v1.0__qwen3.5-9b-4bit__offline_zh__t06__a01`：generation_failure，answer cut off at max_tokens

## 每次运行

| 运行 | 守规则 | ≤5 小时 | 车程也准 | 平均误差 | 未通过的规则 |
|---|---|---|---|---|---|
| v1.0__flint-q4km__offline_zh__t01__a01 | pass | fail | fail | 52 |  |
| v1.0__flint-q4km__offline_zh__t02__a01 | pass | fail | fail | 55 |  |
| v1.0__flint-q4km__offline_zh__t03__a01 | pass | fail | fail | 134 |  |
| v1.0__flint-q4km__offline_zh__t04__a01 | pass | fail | fail | 93 |  |
| v1.0__flint-q4km__offline_zh__t05__a01 | pass | fail | fail | 79 |  |
| v1.0__flint-q4km__offline_zh__t06__a01 | pass | fail | fail | 65 |  |
| v1.0__flint-q4km__offline_zh__t07__a01 | pass | fail | fail | 94 |  |
| v1.0__flint-q4km__offline_zh__t08__a01 | pass | fail | fail | 88 |  |
| v1.0__flint-q4km__offline_zh__t09__a02 | pass | fail | fail | 69 |  |
| v1.0__flint-q4km__offline_zh__t10__a01 | pass | fail | fail | 98 |  |
| v1.0__flint-q4km__online_zh__t01__a01 | pass | pass | fail | 16 |  |
| v1.0__flint-q4km__online_zh__t03__a01 | pass | pass | fail | 18 |  |
| v1.0__flint-q4km__online_zh__t04__a01 | pass | pass | pass | 13 |  |
| v1.0__gemini-3.5-flash-lite__offline_zh__t01__a01 | pass | fail | fail | 53 |  |
| v1.0__gemini-3.5-flash-lite__offline_zh__t02__a01 | pass | pass | fail | 19 |  |
| v1.0__gemini-3.5-flash-lite__offline_zh__t03__a01 | pass | fail | fail | 40 |  |
| v1.0__gemini-3.5-flash-lite__offline_zh__t04__a01 | fail | fail | fail | 32 | all_columns |
| v1.0__gemini-3.5-flash-lite__offline_zh__t05__a01 | pass | fail | fail | 34 |  |
| v1.0__gemini-3.5-flash-lite__online_zh__t01__a01 | pass | fail | fail | 28 |  |
| v1.0__gemini-3.5-flash-lite__online_zh__t02__a01 | pass | fail | fail | 46 |  |
| v1.0__gemini-3.5-flash-lite__online_zh__t03__a01 | pass | fail | fail | 32 |  |
| v1.0__gemini-3.5-flash-lite__online_zh__t04__a01 | pass | pass | fail | 11 |  |
| v1.0__gemini-3.5-flash-lite__online_zh__t05__a01 | pass | fail | fail | 34 |  |
| v1.0__gemini-4-carbon__offline_zh__t01__a01 | pass | pass | fail | 15 |  |
| v1.0__gemini-4-carbon__offline_zh__t02__a01 | pass | pass | fail | 18 |  |
| v1.0__gemini-4-carbon__offline_zh__t03__a01 | pass | pass | fail | 17 |  |
| v1.0__gemini-4-carbon__offline_zh__t04__a01 | pass | pass | fail | 14 |  |
| v1.0__gemini-4-carbon__offline_zh__t05__a01 | pass | pass | fail | 20 |  |
| v1.0__gemini-4-carbon__online_zh__t01__a01 | pass | pass | fail | 15 |  |
| v1.0__gemini-4-carbon__online_zh__t02__a01 | pass | pass | fail | 19 |  |
| v1.0__gemini-4-carbon__online_zh__t03__a01 | pass | pass | fail | 13 |  |
| v1.0__gemini-4-carbon__online_zh__t04__a01 | pass | pass | fail | 15 |  |
| v1.0__gemini-4-carbon__online_zh__t05__a01 | pass | pass | fail | 18 |  |
| v1.0__gemini-4-hydrogen__offline_zh__t01__a01 | pass | pass | pass | 15 |  |
| v1.0__gemini-4-hydrogen__offline_zh__t02__a01 | pass | pass | fail | 11 |  |
| v1.0__gemini-4-hydrogen__offline_zh__t03__a01 | pass | pass | fail | 12 |  |
| v1.0__gemini-4-hydrogen__offline_zh__t04__a01 | pass | pass | fail | 18 |  |
| v1.0__gemini-4-hydrogen__offline_zh__t05__a01 | pass | pass | fail | 12 |  |
| v1.0__gemini-4-hydrogen__online_zh__t01__a04 | pass | pass | fail | 16 |  |
| v1.0__gemini-4-hydrogen__online_zh__t02__a02 | pass | pass | fail | 29 |  |
| v1.0__gemini-4-hydrogen__online_zh__t03__a01 | pass | pass | fail | 18 |  |
| v1.0__gemini-4-hydrogen__online_zh__t04__a02 | pass | pass | fail | 15 |  |
| v1.0__gemini-4-hydrogen__online_zh__t05__a02 | pass | pass | fail | 22 |  |
| v1.0__gemini-4-neon__offline_zh__t01__a01 | pass | pass | fail | 16 |  |
| v1.0__gemini-4-neon__offline_zh__t02__a01 | pass | fail | fail | 31 |  |
| v1.0__gemini-4-neon__offline_zh__t03__a01 | pass | fail | fail | 19 |  |
| v1.0__gemini-4-neon__offline_zh__t04__a01 | pass | fail | fail | 31 |  |
| v1.0__gemini-4-neon__offline_zh__t05__a01 | pass | pass | fail | 17 |  |
| v1.0__gemini-4-neon__online_zh__t01__a01 | pass | pass | fail | 15 |  |
| v1.0__gemini-4-neon__online_zh__t02__a01 | pass | pass | fail | 19 |  |
| v1.0__gemini-4-neon__online_zh__t03__a01 | pass | pass | fail | 14 |  |
| v1.0__gemini-4-neon__online_zh__t04__a01 | pass | pass | fail | 16 |  |
| v1.0__gemini-4-neon__online_zh__t05__a01 | pass | pass | fail | 18 |  |
| v1.0__gemma4-26b-4bit__offline_en__t01__a01 | pass | fail | fail | 43 |  |
| v1.0__gemma4-26b-4bit__offline_en__t02__a01 | pass | fail | fail | 53 |  |
| v1.0__gemma4-26b-4bit__offline_en__t03__a01 | pass | fail | fail | 29 |  |
| v1.0__gemma4-26b-4bit__offline_en__t04__a01 | pass | fail | fail | 50 |  |
| v1.0__gemma4-26b-4bit__offline_en__t05__a01 | pass | fail | fail | 36 |  |
| v1.0__gemma4-26b-4bit__offline_en__t06__a01 | pass | fail | fail | 44 |  |
| v1.0__gemma4-26b-4bit__offline_en__t07__a01 | pass | fail | fail | 37 |  |
| v1.0__gemma4-26b-4bit__offline_en__t08__a01 | pass | fail | fail | 45 |  |
| v1.0__gemma4-26b-4bit__offline_en__t09__a01 | pass | fail | fail | 34 |  |
| v1.0__gemma4-26b-4bit__offline_en__t10__a01 | pass | fail | fail | 37 |  |
| v1.0__gemma4-26b-4bit__offline_zh__t01__a01 | pass | fail | fail | 39 |  |
| v1.0__gemma4-26b-4bit__offline_zh__t02__a01 | pass | fail | fail | 49 |  |
| v1.0__gemma4-26b-4bit__offline_zh__t03__a01 | pass | fail | fail | 49 |  |
| v1.0__gemma4-26b-4bit__offline_zh__t04__a01 | pass | fail | fail | 36 |  |
| v1.0__gemma4-26b-4bit__offline_zh__t05__a01 | pass | fail | fail | 65 |  |
| v1.0__gemma4-26b-4bit__offline_zh__t06__a01 | pass | fail | fail | 53 |  |
| v1.0__gemma4-26b-4bit__offline_zh__t07__a01 | pass | fail | fail | 66 |  |
| v1.0__gemma4-26b-4bit__offline_zh__t08__a01 | pass | fail | fail | 46 |  |
| v1.0__gemma4-26b-4bit__offline_zh__t09__a01 | pass | fail | fail | 44 |  |
| v1.0__gemma4-26b-4bit__offline_zh__t10__a01 | pass | fail | fail | 42 |  |
| v1.0__gemma4-26b-4bit__online_zh__t01__a01 | pass | fail | fail | 33 |  |
| v1.0__gemma4-26b-4bit__online_zh__t02__a01 | pass | fail | fail | 54 |  |
| v1.0__gemma4-26b-4bit__online_zh__t03__a01 | pass | fail | fail | 55 |  |
| v1.0__gemma4-26b-4bit__online_zh__t04__a01 | pass | fail | fail | 38 |  |
| v1.0__gemma4-26b-4bit__online_zh__t05__a01 | pass | fail | fail | 42 |  |
| v1.0__glm-4.7-flash-6bit__offline_zh__t01__a01 | fail | fail | fail | 56 | all_destinations |
| v1.0__glm-4.7-flash-6bit__offline_zh__t02__a01 | pass | fail | fail | 117 |  |
| v1.0__glm-4.7-flash-6bit__offline_zh__t03__a01 | pass | fail | fail | 98 |  |
| v1.0__glm-4.7-flash-6bit__offline_zh__t04__a01 | pass | fail | fail | 72 |  |
| v1.0__glm-4.7-flash-6bit__offline_zh__t05__a01 | pass | fail | fail | 51 |  |
| v1.0__glm-4.7-flash-6bit__offline_zh__t06__a01 | fail | fail | fail | 111 | all_destinations |
| v1.0__glm-4.7-flash-6bit__offline_zh__t07__a01 | pass | fail | fail | 75 |  |
| v1.0__glm-4.7-flash-6bit__offline_zh__t08__a01 | pass | fail | fail | 61 |  |
| v1.0__glm-4.7-flash-6bit__offline_zh__t09__a01 | pass | fail | fail | 57 |  |
| v1.0__glm-4.7-flash-6bit__offline_zh__t10__a01 | pass | fail | fail | 180 |  |
| v1.0__glm-4.7-flash-6bit__online_zh__t01__a01 | fail | fail | fail | 24 | all_destinations |
| v1.0__glm-4.7-flash-6bit__online_zh__t02__a01 | pass | fail | fail | 53 |  |
| v1.0__glm-4.7-flash-6bit__online_zh__t03__a01 | pass | fail | fail | 22 |  |
| v1.0__glm-4.7-flash-6bit__online_zh__t04__a01 | pass | fail | fail | 37 |  |
| v1.0__glm-4.7-flash-6bit__online_zh__t05__a01 | pass | fail | fail | 27 |  |
| v1.0__inkling2-mini-4bit__offline_zh__t01__a01 | pass | fail | fail | 94 |  |
| v1.0__inkling2-mini-4bit__offline_zh__t02__a01 | pass | fail | fail | 78 |  |
| v1.0__inkling2-mini-4bit__offline_zh__t03__a01 | pass | fail | fail | 98 |  |
| v1.0__inkling2-mini-4bit__offline_zh__t04__a01 | pass | fail | fail | 79 |  |
| v1.0__inkling2-mini-4bit__offline_zh__t05__a01 | fail | fail | fail | 64 | all_columns |
| v1.0__inkling2-mini-4bit__offline_zh__t06__a01 | fail | fail | fail | 68 | every_day_listed all_columns |
| v1.0__inkling2-mini-4bit__offline_zh__t07__a01 | pass | fail | fail | 84 |  |
| v1.0__inkling2-mini-4bit__offline_zh__t08__a01 | pass | fail | fail | 72 |  |
| v1.0__inkling2-mini-4bit__offline_zh__t09__a01 | pass | fail | fail | 58 |  |
| v1.0__inkling2-mini-4bit__offline_zh__t10__a01 | pass | fail | fail | 79 |  |
| v1.0__inkling2-mini-4bit__online_zh__t01__a01 | pass | fail | fail | 17 |  |
| v1.0__inkling2-mini-4bit__online_zh__t02__a01 | pass | pass | fail | 17 |  |
| v1.0__inkling2-mini-4bit__online_zh__t03__a01 | pass | pass | fail | 16 |  |
| v1.0__inkling2-mini-4bit__online_zh__t04__a01 | pass | fail | fail | 16 |  |
| v1.0__inkling2-mini-4bit__online_zh__t05__a01 | pass | fail | fail | 24 |  |
| v1.0__muse-glimmer-1.5-30b-4bit__offline_zh__t01__a01 | pass | fail | fail | 48 |  |
| v1.0__muse-glimmer-1.5-30b-4bit__offline_zh__t02__a01 | pass | fail | fail | 45 |  |
| v1.0__muse-glimmer-1.5-30b-4bit__offline_zh__t03__a01 | pass | fail | fail | 56 |  |
| v1.0__muse-glimmer-1.5-30b-4bit__offline_zh__t04__a01 | pass | fail | fail | 54 |  |
| v1.0__muse-glimmer-1.5-30b-4bit__offline_zh__t05__a01 | pass | fail | fail | 41 |  |
| v1.0__muse-glimmer-1.5-30b-4bit__offline_zh__t06__a01 | pass | fail | fail | 47 |  |
| v1.0__muse-glimmer-1.5-30b-4bit__offline_zh__t07__a01 | pass | fail | fail | 57 |  |
| v1.0__muse-glimmer-1.5-30b-4bit__offline_zh__t08__a01 | pass | fail | fail | 52 |  |
| v1.0__muse-glimmer-1.5-30b-4bit__offline_zh__t09__a01 | pass | fail | fail | 60 |  |
| v1.0__muse-glimmer-1.5-30b-4bit__offline_zh__t10__a01 | pass | fail | fail | 38 |  |
| v1.0__muse-glimmer-1.5-30b-4bit__online_zh__t01__a01 | pass | pass | fail | 13 |  |
| v1.0__muse-glimmer-1.5-30b-4bit__online_zh__t02__a01 | fail | fail | fail | 21 | returns_to_los_angeles returns_in_time |
| v1.0__muse-glimmer-1.5-30b-4bit__online_zh__t03__a01 | pass | pass | fail | 25 |  |
| v1.0__muse-glimmer-1.5-30b-4bit__online_zh__t04__a01 | fail | fail | fail | 26 | returns_in_time |
| v1.0__muse-glimmer-1.5-30b-4bit__online_zh__t05__a01 | pass | pass | fail | 17 |  |
| v1.0__muse-glimmer-30b-4bit__offline_zh__t01__a01 | pass | fail | fail | 31 |  |
| v1.0__muse-glimmer-30b-4bit__offline_zh__t02__a01 | pass | fail | fail | 48 |  |
| v1.0__muse-glimmer-30b-4bit__offline_zh__t03__a01 | pass | fail | fail | 45 |  |
| v1.0__muse-glimmer-30b-4bit__offline_zh__t04__a01 | pass | fail | fail | 41 |  |
| v1.0__muse-glimmer-30b-4bit__offline_zh__t05__a01 | pass | fail | fail | 42 |  |
| v1.0__muse-glimmer-30b-4bit__offline_zh__t06__a01 | pass | fail | fail | 34 |  |
| v1.0__muse-glimmer-30b-4bit__offline_zh__t07__a01 | fail | fail | fail | 33 | every_day_listed |
| v1.0__muse-glimmer-30b-4bit__offline_zh__t08__a01 | fail | fail | fail | 35 | all_destinations |
| v1.0__muse-glimmer-30b-4bit__offline_zh__t09__a01 | pass | pass | fail | 23 |  |
| v1.0__muse-glimmer-30b-4bit__offline_zh__t10__a01 | fail | fail | fail | 29 | every_day_listed all_columns |
| v1.0__muse-glimmer-30b-4bit__online_zh__t01__a01 | pass | pass | fail | 16 |  |
| v1.0__muse-glimmer-30b-4bit__online_zh__t02__a01 | pass | pass | pass | 13 |  |
| v1.0__muse-glimmer-30b-4bit__online_zh__t03__a01 | pass | pass | pass | 18 |  |
| v1.0__nemochonk-nano-iq3xxs__offline_zh__t01__a01 | pass | fail | fail | 40 |  |
| v1.0__nemochonk-nano-iq3xxs__offline_zh__t02__a01 | fail | fail | fail | 39 | all_destinations |
| v1.0__nemochonk-nano-iq3xxs__offline_zh__t03__a01 | pass | fail | fail | 46 |  |
| v1.0__nemochonk-nano-iq3xxs__offline_zh__t04__a01 | pass | fail | fail | 50 |  |
| v1.0__nemochonk-nano-iq3xxs__offline_zh__t05__a01 | fail | fail | fail | 46 | weekdays_correct |
| v1.0__nemochonk-nano-iq3xxs__offline_zh__t06__a01 | pass | fail | fail | 34 |  |
| v1.0__nemochonk-nano-iq3xxs__offline_zh__t07__a01 | pass | fail | fail | 31 |  |
| v1.0__nemochonk-nano-iq3xxs__offline_zh__t08__a01 | pass | fail | fail | 48 |  |
| v1.0__nemochonk-nano-iq3xxs__offline_zh__t09__a01 | pass | pass | fail | 22 |  |
| v1.0__nemochonk-nano-iq3xxs__offline_zh__t10__a01 | fail | fail | fail | 40 | weekdays_correct |
| v1.0__nemochonk-nano-iq3xxs__online_zh__t01__a01 | pass | pass | fail | 15 |  |
| v1.0__nemochonk-nano-iq3xxs__online_zh__t04__a01 | pass | pass | fail | 14 |  |
| v1.0__nemochonk-nano-iq3xxs__online_zh__t05__a01 | pass | pass | fail | 19 |  |
| v1.0__qwen3.5-9b-4bit__offline_zh__t01__a01 | pass | fail | fail | 112 |  |
| v1.0__qwen3.5-9b-4bit__offline_zh__t02__a02 | pass | fail | fail | 76 |  |
| v1.0__qwen3.5-9b-4bit__offline_zh__t03__a01 | pass | fail | fail | 90 |  |
| v1.0__qwen3.5-9b-4bit__offline_zh__t04__a02 | fail | fail | fail | 85 | every_day_listed weekdays_correct |
| v1.0__qwen3.5-9b-4bit__offline_zh__t05__a02 | pass | fail | fail | 105 |  |
| v1.0__qwen3.5-9b-4bit__offline_zh__t07__a01 | pass | fail | fail | 90 |  |
| v1.0__qwen3.5-9b-4bit__offline_zh__t08__a01 | fail | fail | fail | 96 | every_day_listed |
| v1.0__qwen3.5-9b-4bit__offline_zh__t09__a01 | pass | fail | fail | 107 |  |
| v1.0__qwen3.5-9b-4bit__offline_zh__t10__a01 | pass | fail | fail | 119 |  |
| v1.0__qwen3.5-9b-4bit__online_zh__t01__a01 | fail | fail | fail | 44 | all_destinations |
| v1.0__qwen3.5-9b-4bit__online_zh__t02__a01 | pass | fail | fail | 41 |  |
| v1.0__qwen3.5-9b-4bit__online_zh__t03__a01 | pass | fail | fail | 55 |  |
| v1.0__qwen3.5-9b-4bit__online_zh__t04__a01 | fail | fail | fail | 62 | every_day_listed weekdays_correct |
| v1.0__qwen3.5-9b-4bit__online_zh__t05__a01 | pass | fail | fail | 54 |  |
| v1.0__qwen4-35b-4bit__offline_en__t01__a01 | pass | pass | fail | 49 |  |
| v1.0__qwen4-35b-4bit__offline_en__t02__a01 | fail | fail | fail | 79 | all_columns |
| v1.0__qwen4-35b-4bit__offline_en__t03__a01 | fail | fail | fail | 40 | returns_to_los_angeles returns_in_time all_destinations |
| v1.0__qwen4-35b-4bit__offline_en__t04__a01 | pass | fail | fail | 47 |  |
| v1.0__qwen4-35b-4bit__offline_en__t05__a01 | fail | fail | fail | 19 | all_destinations |
| v1.0__qwen4-35b-4bit__offline_en__t06__a01 | pass | fail | fail | 65 |  |
| v1.0__qwen4-35b-4bit__offline_en__t07__a01 | fail | fail | fail | 44 | every_day_listed |
| v1.0__qwen4-35b-4bit__offline_en__t08__a01 | pass | fail | fail | 36 |  |
| v1.0__qwen4-35b-4bit__offline_en__t09__a01 | pass | fail | fail | 48 |  |
| v1.0__qwen4-35b-4bit__offline_en__t10__a01 | pass | fail | fail | 47 |  |
| v1.0__qwen4-35b-4bit__offline_zh__t01__a01 | pass | fail | fail | 91 |  |
| v1.0__qwen4-35b-4bit__offline_zh__t02__a01 | pass | fail | fail | 55 |  |
| v1.0__qwen4-35b-4bit__offline_zh__t03__a01 | pass | fail | fail | 77 |  |
| v1.0__qwen4-35b-4bit__offline_zh__t04__a01 | fail | fail | fail | 116 | all_destinations |
| v1.0__qwen4-35b-4bit__offline_zh__t05__a01 | pass | fail | fail | 67 |  |
| v1.0__qwen4-35b-4bit__offline_zh__t06__a01 | pass | fail | fail | 57 |  |
| v1.0__qwen4-35b-4bit__offline_zh__t07__a01 | fail | fail | fail | 51 | all_destinations |
| v1.0__qwen4-35b-4bit__offline_zh__t08__a01 | pass | fail | fail | 123 |  |
| v1.0__qwen4-35b-4bit__offline_zh__t09__a01 | pass | fail | fail | 81 |  |
| v1.0__qwen4-35b-4bit__offline_zh__t10__a01 | pass | fail | fail | 85 |  |
| v1.0__qwen4-35b-4bit__online_zh__t01__a01 | pass | fail | fail | 40 |  |
| v1.0__qwen4-35b-4bit__online_zh__t02__a01 | pass | fail | fail | 40 |  |
| v1.0__qwen4-35b-4bit__online_zh__t03__a01 | pass | fail | fail | 14 |  |
| v1.0__qwen4-35b-4bit__online_zh__t04__a01 | fail | fail | fail | 58 | all_destinations |
| v1.0__qwen4-35b-4bit__online_zh__t05__a01 | fail | fail | fail | 23 | all_destinations |
| v1.0__qwen4-35b-6bit__offline_zh__t01__a01 | pass | fail | fail | 79 |  |
| v1.0__qwen4-35b-6bit__offline_zh__t02__a01 | pass | fail | fail | 56 |  |
| v1.0__qwen4-35b-6bit__offline_zh__t03__a01 | pass | fail | fail | 55 |  |
| v1.0__qwen4-35b-6bit__offline_zh__t04__a01 | fail | fail | fail | 71 | every_day_listed all_columns |
| v1.0__qwen4-35b-6bit__offline_zh__t05__a01 | pass | fail | fail | 40 |  |
| v1.0__qwen4-35b-6bit__offline_zh__t06__a01 | fail | fail | fail | 51 | returns_to_los_angeles returns_in_time all_destinations |
| v1.0__qwen4-35b-6bit__offline_zh__t07__a01 | pass | fail | fail | 50 |  |
| v1.0__qwen4-35b-6bit__offline_zh__t08__a01 | fail | fail | fail | 52 | every_day_listed weekdays_correct |
| v1.0__qwen4-35b-6bit__offline_zh__t09__a01 | fail | fail | fail | 69 | weekdays_correct |
| v1.0__qwen4-35b-6bit__offline_zh__t10__a01 | fail | fail | fail | 51 | weekdays_correct |
| v1.0__qwen4-35b-6bit__online_zh__t01__a01 | pass | fail | fail | 36 |  |
| v1.0__qwen4-35b-6bit__online_zh__t02__a01 | pass | fail | fail | 24 |  |
| v1.0__qwen4-35b-6bit__online_zh__t03__a01 | pass | fail | fail | 20 |  |
| v1.0__qwen4-35b-6bit__online_zh__t04__a01 | pass | fail | fail | 36 |  |
| v1.0__qwen4-35b-6bit__online_zh__t05__a01 | pass | fail | fail | 18 |  |

## 没认出的地名

可能是少见译名，也可能是编的，需人工判断；相关日子记为待核对。

基拉霍米（1）、基拉霍米国家公园（1）、水晶洞（1）、巴泽尔（1）、佛塞特（1）、凯巴布（1）、彼得福尔斯（1）、棺材森林（1）、棺材森林国家公园（1）、Bluewater Lake（1）、Bluewater Lake (NM)（1）、朱树树（1）、朱树树国家公园（1）、Big Bend South（1）、Big Bend South Drive（1）、Anza（1）、Chalfant（1）、Lynwood（1）、Skiatook（1）、66 号公路（1）、华塞（1）、庞培古城堡/公园（1）、卡洪峰（1）、卡洪峰（Cajon Pass，休整）（1）、尼德兰（1）、凯撒泉（1）、凯撒泉野营地（Pinyon Point/Ranchita）（1）、庞梅西亚（1）、瓜奈斯特（1）、瓜奈斯特（Imperial Natl Wildlife Refuge）（1）、盐渍 flats（1）

## 数据来源

车程：OpenStreetMap 数据（ODbL），Valhalla 计算，不含实时路况。接近界线的日子用 Google Routes API 复核，只保留是否超限的结论。
