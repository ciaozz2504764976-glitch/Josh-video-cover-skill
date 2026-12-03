# Dreamina / Seedream 适配器

默认流程用 Codex `image_gen`（GPT Image 2）。只有用户点名即梦 / Seedream、Image 2 明显不达标，或要做同题双引擎对照时才读本页。两个引擎共享同一份内容决策（文案、人像、主物、选中的竖版），但各用各的提示词结构，不要把 Image 2 的长提示词直接翻译给 Dreamina。

## 引擎分工

| 用途 | 引擎 | 规则 |
| --- | --- | --- |
| 默认主推 | Codex `image_gen` / GPT Image 2 | 使用风格参考、人物身份参考和严格的画面契约，先争取视觉上限。 |
| 稳定备选 | Dreamina / Seedream | 默认 `5.0 + 2K + recipe-direct`；共享内容决策，但使用 Dreamina 题材短配方。只在用户要求或双引擎对照时使用。 |
| 历史保底 | `scripts/cover_pipeline.py --engine dreamina` | 保留旧链路与旧 Seedream 配方，不把 Image 2 的提示词反灌进去。 |

仅在实际使用 Dreamina 时检测版本；不要猜 Seedream 版本。先运行：

```bash
python3 scripts/detect_dreamina_capabilities.py --requested auto
```

当前 CLI 没有报告 Pro 字样时，不能把泛 `5.0` 标为 `5.0 Pro`。CLI 更新并报告 Pro 模型后，适配器会自动选择它。

## 何时用

Image 2 未达标、用户要求 Seedream、或用户要求同题 A/B 时，复用同一 job：

```bash
python3 scripts/codex_showcase_prompt_builder.py \
  --job "$WORKDIR/cover_job.json" --analysis "$WORKDIR/analysis.json" \
  --ratio 3:4 --engine dreamina --dreamina-model auto \
  --dreamina-mode recipe-direct --dreamina-resolution 2k \
  --out "$WORKDIR/covers_seedream"
```

读取 manifest 中的 `dreamina_command`，先核对模型能力、比例、标题契约和路径，再原生执行：

```bash
python3 scripts/execute_dreamina_manifest.py \
  --manifest "$WORKDIR/covers_seedream/cover_requests.json"
```

该脚本不会二次裁切；比例按快交付规则检查，明显不符时失败。不要用旧 `generate_ai_covers.py` 传输 4:3 请求，因为它会按历史竖版画布裁图。不要把两台模型的输出混成“不同创意路线”；它们是同一创意计划的不同渲染器。

Dreamina 必须走自己的适配器，不直接复用 Image 2 长提示词：

- 默认 `recipe-direct` 对齐已验收的 v1.1：真人路线只传一张 `identity_reference`，无人路线纯 `text2image`；不传案例封面、选中竖版、UI 截图或内容帧。模型靠题材配方直生，不做垫图模仿。唯一例外是 `creator_product_interaction`：品牌物精度决定成败时使用 `grounded`，参考图严格限制为一张身份图加一张当前官方品牌资产。
- 默认使用 `2K`。`4K` 只作为固定其他变量后的单独 A/B，不把更高分辨率误当作更好构图。
- Dreamina 的 4:3 仍要求用户先选中 3:4，默认把该成片作为 `selected_vertical_reference`，并结合身份图、官方品牌物和 Dreamina 短配方原生重构横版；它是系列续作参考，不是扩图母版。若参考导致横版机械照搬、重复文字或构图变挤，仅重跑该横版并使用 `--no-dreamina-use-selected-cover` 回退到无成片参考的原生重生。
- 提示词必须是短中文视觉配方：主题、单一构图、一个结果物、人物动作、字体材质、配色和禁项。不要带完整视频分析、证明链、英文续作契约或多套相反构图。
- 从“冲击海报 / 复古编辑 / 电影场景”路线库中默认只选两条，构图和材质都要拉开，不只是换人物姿势；不要求把路线库全部生成。
- `creator_product_interaction` 从“稳定持物 / 广角递近 / 动态拔高”路线库中默认只选两条，都要守住准确文字、人物和品牌物。动态拔高可使用立体编辑大字、官方品牌色侧光、近景品牌物和更强动作。其 4:3 动态版默认采用“品牌物固定落地 + 人物明确指向”，不复用竖版的双手递近或接住动作；标题按产品锚点与结论重字分级。两版不得退化为同一张黑底产品肖像。
- 只有真实主体精度明显比美感更重要时，才显式改用 `--dreamina-mode grounded --content-reference '<结果帧>'`；一次最多再加一张内容图，并单独质检 UI 泄漏和版式变碎。
- 先看 `180x240` 缩略图。大面积空底、画中画、截图矩形、椅子原背景、杂字、人物近脸贴图或服装漂移，均视为失败并只重跑对应路线。

旧 Seedream 保底命令和配方保持独立，不用新适配器覆盖；新旧模型对照时固定视频、文案、人像、内容帧、比例和路线，只改变模型或适配器一个变量。
