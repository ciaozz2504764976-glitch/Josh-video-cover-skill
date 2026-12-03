---
name: video-cover-generator
description: "为抖音、快手、小红书和视频号制作视频封面。先读口播和画面，标题从口播开头压缩；可登记创作者自己的封面系列并沿用风格；默认两张 3:4 竖版，选定后续作一张原生 4:3 横版，并做缩略图和主页格子检查。用户要求视频封面、短视频封面或给视频做封面时使用。"
---

# Video Cover Generator v3.0

目标：做出在信息流小图里一眼看懂、有质感、让这个账号的观众想点的封面。

## 好封面公式（每张都要满足）

1. **一句话**：标题来自口播开头，压成 2–3 行；最大、用强调色的那一行是结果或关键词。
2. **一个主物**：片里的比喻物或结果（一本手册、一套表情包、一件成品），缩到 240px 宽还认得出。直接贴界面截图当主物不合格。
3. **一个动作**：有真人时，人举着、指着或递出主物，用手和视线把注意力带到主物和标题上，不是站在旁边。
4. **一身系列皮肤**：视频属于登记过的系列时，照系列来：上一期定稿当 Image 1 风格参考，纸、字、配色、印章跟着走。没有系列时，案例里的配色只作参考，不当默认模板。
5. **小图看得清**：在 180×240 / 320×240 缩略图和主页格子里，字和主物都读得出。

**事实铁律**：数字、结论、收入、排名、“靠 X 做到 Y”只能来自口播、字幕、视频标题、用户补充或画面里看得见的东西。

## 默认交付：两竖一横

- 默认只生成两张构图真正不同的 3:4 竖版；用户选定后，续作一张原生 4:3 横版。用户明确要求时才加方案。
- 复用本视频已有的分析、确认和参考图；接着选图或做横版时，不重新转写、抽帧或重问标题。
- 每张生成后立刻检查，过了就马上展示，不等另一张。只重做出问题的那张，默认最多补一次；仍不达标就说明问题，让用户决定。
- 比例按原生目标请求。没有严格上传规格时，`abs((宽/高)/目标比例 - 1) <= 0.002` 可接受并记录实际尺寸；明确要求严格比例时给构建器加 `--exact-aspect-ratio`。禁止用裁切、拉伸、拼贴冒充原生横版。
- 横版通过检查就登记为最终交付，不强制再做 A/B。默认不建 HTML 评审页，用户要求时才运行 `scripts/generate_showcase_review_page.py`。

## 用什么生图

| 环境 | 做法 |
| --- | --- |
| **Codex（主力）** | 内置 `image_gen`，走 ChatGPT 订阅，不需要 API Key。每条路线先按 `reference_images` 的顺序逐张 `view_image`，再调用 `image_gen`，提示词里的“Image N”就是第 N 张看过的图。生成的图在 `$CODEX_HOME/generated_images/` 下，复制到该路线的 `expected_output`。 |
| 有 OpenAI API 的环境 | 用环境里已配置的 gpt-image-2 生图 / 改图命令，参考图按 `reference_images` 原顺序传入，结果存到 `expected_output`。 |
| API 余额用完（如报 `credit_balance_exhausted`） | 不改用别的方法硬做。先把构建器那一步跑完（`cover_requests.json` 已生成），再告诉用户：在 Codex 里说「继续这个封面任务：<job 所在文件夹>」。Codex 用第 0 步接着做，做完把图放回原位。 |
| Codex 和 API 都不能用 | 最后保底：`scripts/code_cover.py` 用真照片抠图加代码排版。弱点：人没有动作，截图当主物在小图里看不清，质感比生成图平。用前告诉用户这些弱点。 |
| 即梦 / Seedream | 用户点名、Image 2 明显不达标或要做双引擎对照时，读 [dreamina_adapter.md](references/dreamina_adapter.md)。 |

## 流程

### 0. 接手已有任务

```bash
python3 scripts/cover_workflow_state.py next --job '<job 文件夹>/cover_job.json'
```

它会说任务走到哪一步、哪些路线还没出图、每张参考图的顺序和角色、图存到哪。照着做，不重做已经完成或确认过的步骤。

### 1. 建目录、读口播、看画面

```bash
WORKDIR="$HOME/Desktop/video-covers/<video-stem>_$(date '+%Y%m%d_%H%M%S')"
mkdir -p "$WORKDIR/frames"
python3 scripts/transcribe.py --video '<video.mp4>' --out-dir "$WORKDIR/transcript" [--script '<稿子>'] [--srt '<字幕>']
python3 scripts/extract_frames.py --video '<video.mp4>' --output-dir "$WORKDIR/frames" --count 16
python3 scripts/cover_workflow_state.py init --job "$WORKDIR/cover_job.json" --video '<video.mp4>'
```

- **先读口播**：有稿子用稿子，有字幕用字幕（视频旁边同名的 `.srt` 会被自动找到），都没有才用本地 whisper.cpp 转写（可加 `--hint '画面里看到的产品名'` 帮它拼对）。whisper 会听错英文名和专有名词（例如把 Skill 听成 Scale），以画面和稿子为准。缺工具或模型时，命令会说缺什么；先告诉用户缺什么、多大，用户同意后再装，或者请用户给稿子 / 字幕。
- 读完 `transcript.json` 的 `opening`（口播开头原话）和全文，再亲自看 6–10 张分散的帧，另外找结果展示帧和清晰正脸帧。
- 写 `$WORKDIR/analysis.json`：

```json
{
  "content_summary": "一句话内容",
  "spoken_opening": "口播开头原话（来自 transcript.json 的 opening）",
  "spoken_hook": "口播里最抓人的一句（可与开头相同）",
  "transcript_source": "script|srt|whisper|none",
  "hook_summary": "为什么值得点开",
  "verified_proof": ["口播里说过或画面里看得见的数字、结果"],
  "cover_promise": "封面承诺",
  "proof_chain": ["问题", "方法", "结果"],
  "hero_object": "唯一放大的主物：片里的比喻物或结果，写清颜色、形状、有没有字",
  "hero_action": "人怎么和主物互动，例如 holds it up toward the viewer like presenting a textbook",
  "evidence_object": "可选的一个小证据物",
  "series": "可选：登记过的系列 id",
  "content_reference_frames": ["最能证明结果的 1 张帧"],
  "pose_reference_frame": "完整上半身的帧",
  "selected_style_profile": "可选风格族 id",
  "has_real_person": true,
  "portrait_frame_quality": "good|poor"
}
```

`transcript_source` 只有视频确实没有人声时才写 `none`，否则 `spoken_opening` 不能为空，登记时会被拦下。

风格族只在题材匹配时用：相机 / 摄影器材实测且有真实样片 → `camera_review_editorial`；真人 + 官方品牌物 + 短判断标题 → `creator_product_interaction`，此时 `hero_object` 必须写明当前官方 Logo 或产品，并用 `--content-reference '<官方资产>'` 传入（缺了构建器会拒绝），细则见 [creator_product_interaction_playbook.md](references/creator_product_interaction_playbook.md)。登记了系列时，系列优先于风格族。

```bash
python3 scripts/cover_workflow_state.py record-analysis --job "$WORKDIR/cover_job.json" --analysis "$WORKDIR/analysis.json"
```

### 2. 一次问完：人像和标题

先复用已有决定：用户给了标题、指定了人像或系列，直接登记，不再出候选。只缺一项就只问一项；两项都缺且 `has_real_person=true` 时，同一条消息里一起问，不要先问一项、等回复再问另一项。

**系列**：`python3 scripts/cover_series.py list` 看已登记的系列。视频明显属于某个系列（同一账号的同一栏目、用户说“和上期一样”）就直接用，在 `analysis.json` 写 `series`；拿不准才顺带问一句。

**人像**：1. 上传人像（推荐）；2. 取视频帧（仅 `portrait_frame_quality=good` 时提供，会重绘，神似但不精确）；3. 不放人像。系列登记了固定照片，且用户同意用它时，用 `--series <id>` 代替 `--portrait`。

**标题**：读 [cover_title_strategy.md](references/cover_title_strategy.md)，给 3 个候选：

- **A. 口播开头版（必有）**：把 `spoken_opening` 压成 2–3 行，保留原话关键词。
- **B. 收益承诺版**：锚点 + 看完能得到什么。
- **C. 任务型探索版**：锚点 + 具体痛点 / 好奇 / 反差。

每个候选按封面上的样子逐行写，标出最大的强调行，并写清口播依据和证据物。`cover_ledger.py summary` 有数据时，顺带说一句这个账号过去哪类标题点击率更高（样本少时只作参考）。最后请用户一次回复组合，例如 `1A`。

```bash
python3 scripts/cover_workflow_state.py choose-person --job "$WORKDIR/cover_job.json" \
  --mode <uploaded-photo|frame-cutout|no-person> [--portrait '<照片>' | --series <id>]
python3 scripts/cover_workflow_state.py choose-title --job "$WORKDIR/cover_job.json" \
  --line '<第一行>' --line '<第二行>' --line '<第三行>' [--accent-line 3] --source opening [--tricky '<易错字>']
```

没有真人时 `--mode auto`。用户说“全自动”时可代选，但要把选择写进 job。用户要求文案一字不改时禁止压缩；用户要求创意短写时，不能新增事实和数字，并说明改了哪些字。

### 3. 两张 3:4：两个具体画面

在 `analysis.json` 里加两条 `cover_scenes`。每条用一两句英文写**具体画面**：人在哪、怎么拿或指主物、主物长什么样、证据物放哪、有没有一个手绘箭头或圈。不要写“冲击海报”这类空话。两条要在构图和动作上真正不同，例如“本人在右下把主物举向镜头” vs “主物放大在前景，本人在后面用食指指着它”。

```json
"cover_scenes": [
  {"id": "A_hold", "label": "举着主物", "scene": "The presenter stands in the lower right ~50% of the canvas height, waist-up, holding up <hero> toward the viewer. Lower left, slightly behind his elbow: <evidence>. One hand-drawn arrow from the evidence toward the accent line."},
  {"id": "B_point", "label": "指着主物", "scene": "<hero> is big in the lower-left foreground, tilted toward the lens; the presenter on the right points at it with one clear index finger."}
]
```

```bash
python3 scripts/codex_showcase_prompt_builder.py --job "$WORKDIR/cover_job.json" --analysis "$WORKDIR/analysis.json" \
  --ratio 3:4 --out "$WORKDIR/covers_3x4" [--series <id>]
```

构建器会把系列的最新定稿放成 Image 1 风格参考、照片放成身份参考，逐行写死文案和颜色，列出易错字，并加上标题占比、主物、动作、批注和禁项要求。没有 `cover_scenes` 时会退回通用路线库（`--routes`、`--vertical-count` 仍可用），但效果通常不如具体画面。

读 `$WORKDIR/covers_3x4/cover_requests.json`，每条路线按上面“用什么生图”出图，存到 `expected_output`。参考图角色：

- `style_reference`：系列或风格参考，只学纸 / 背景、字的做法、配色、印章和层级，绝不复制它的字、人、物和布局。
- `identity_reference`：只锁定本人的脸、发型和可见服装。
- `content_reference`：当前视频真实的产品、官方品牌物或结果。
- `selected_vertical_reference`：（横版）用户选中的竖版。

每张出完马上检查（见检查清单），并生成主页格子预览：

```bash
python3 scripts/feed_preview.py --candidate '<图>' [--series <id>] --out "$WORKDIR/preview_<route>.png"
```

通过就展示给用户，然后登记，等用户选：

```bash
python3 scripts/cover_workflow_state.py register-candidate --job "$WORKDIR/cover_job.json" --ratio 3:4 \
  --route '<route>' --image '<图>' --manifest "$WORKDIR/covers_3x4/cover_requests.json"
python3 scripts/cover_workflow_state.py select-vertical --job "$WORKDIR/cover_job.json" --route '<选中的 route>'
```

### 4. 一张 4:3：续作选中的竖版

```bash
python3 scripts/codex_showcase_prompt_builder.py --job "$WORKDIR/cover_job.json" --analysis "$WORKDIR/analysis.json" \
  --ratio 4:3 --out "$WORKDIR/covers_4x3"
```

默认只出一张 `thumbnail` 横版：保留选中竖版的文案、人物和服装、主物、动作、配色和字的做法，按横版重新构图。标题块占画面 50–60%（宽度过半、高度约 75–80%），人脸要大，主物可以压住标题块边缘但不能挡字。需要特别的横版构图时，在对应 scene 里加 `landscape_scene`。用户要求对照时才用 `--landscape-variants both`。严禁 `generate_landscape_from_cover.py`、拉伸、拼贴或裁切。用 320×240 缩略图检查，通过后 `register-candidate --ratio 4:3`，再 `select-landscape`，job 完成。

### 5. 交付后：沉淀

- 属于系列时，用户确认定稿后，把两张定稿加成系列的最新参考：`python3 scripts/cover_series.py add-reference --id <id> --ratio 3:4 --image '<竖版定稿>'`（横版同理）。
- 记进封面战绩表：`python3 scripts/cover_ledger.py add --title '<封面文字>' --title-type opening --hero-kind metaphor --action hold --series <id> --image '<竖版定稿>' [--published YYYY-MM-DD]`。
- 提醒用户：发布 3 天左右，把后台的封面点击率告诉你，用 `cover_ledger.py update --id <id> --ctr <百分比>` 补上。`cover_ledger.py pending` 列出还没补的。

## 检查清单（每张都过）

先看原图，再看 `feed_preview.py` 的小图和主页格子：

- **文案**：逐字核对，没有错字、漏字、重复、粘连或多出来的字；易错字（如「包」）单独看一遍。
- **一眼读懂**：缩到 180×240（横版 320×240）后，最大的那行字先被读到，标题没被人或主物挡住。
- **主物**：缩到 240px 宽还认得出是什么。直接贴界面截图、图表当主物算不合格。
- **动作**：人举着、指着或递出主物；只是站在旁边算不合格。
- **批注**：手写批注、圈、箭头不挨着别的数字（「9」挨着「4」会被读成「49」）。
- **人**：脸和服装没漂移，手、手臂、肩膀完整自然，人不缩成远景。
- **两版有区别**：构图、动作和主视觉重心真不一样，不是同一张换姿势。
- **系列**：放进主页格子和前几期排在一起，像同一个系列，同时新封面能跳出来。
- **气质**：像精选封面，不像课程海报、PPT、仪表盘或通用 AI 模板；没有 Logo、水印、二维码、平台标记。

有问题只重做那张，并告诉用户在修什么。不为轻微材质差异或像素舍入重做。

## 系列与代码保底

- 登记 / 更新系列、字段说明：读 [series_and_fallback.md](references/series_and_fallback.md)。系列存在 `$VIDEO_COVER_HOME`（默认 `~/.video-cover`），不在 Skill 仓库里，Codex 和 Claude Code 共用。
- 代码保底 `scripts/code_cover.py` 的用法和弱点也在同一页。只在 Codex 和 API 都不能生图时用，交付时说明是代码拼版。

## 选定后的修改

- 用户只问建议时先给判断，明确要改图时再生成。以选中成片作编辑参考，保留原文件。
- 自然神态、人物身份和整体风格优先，不自动加夸张表情、“嘘”手势、金钱符号或底部角标。
- 用户回到原版时直接恢复原版和已有的匹配横版，不重新生成。

## 参考资料

- [cover_title_strategy.md](references/cover_title_strategy.md)：口播开头版、锚点 + 理由、证据铁律。
- [series_and_fallback.md](references/series_and_fallback.md)：系列登记、代码保底。
- [paper_print_series_showcase.md](references/paper_print_series_showcase.md)：系列封面案例、真实提示词和返工记录。
- [style_reference_workflow.md](references/style_reference_workflow.md)：参考图角色与内容泄漏防线。
- [style_profiles.json](references/style_profiles.json)：已验证的风格族。
- [creator_product_interaction_playbook.md](references/creator_product_interaction_playbook.md)：真人 + 官方品牌物的竖横版规则。
- [deepseek_portrait_showcase.md](references/deepseek_portrait_showcase.md)、[claude_code_black_orange_showcase.md](references/claude_code_black_orange_showcase.md)、[story_hook_black_gold_design_review.md](references/story_hook_black_gold_design_review.md)：其他案例。
- [dreamina_adapter.md](references/dreamina_adapter.md)：即梦 / Seedream 路线。
- [douyin_cover_standard.md](references/douyin_cover_standard.md)：平台硬红线。

`cover_pipeline.py`、`run_cover_workflow.py`、`generate_ai_covers.py` 等是旧版链路，只用于历史评测，不进默认流程。
