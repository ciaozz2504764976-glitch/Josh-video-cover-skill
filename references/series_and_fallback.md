# 系列登记与代码保底

## 系列怎么登记

系列存在 `$VIDEO_COVER_HOME`（默认 `~/.video-cover`），不在 Skill 仓库里，所以私人照片和未公开的封面不会被上传；Codex 和 Claude Code 装的 Skill 共用同一份系列。

```bash
python3 scripts/cover_series.py register --from-json references/series_example.json \
  --id <系列id> --name '<系列名>' --stamp '<印章字>' --portrait '<本人照片>' \
  --reference '<上一期竖版定稿>' --reference-4x3 '<上一期横版定稿>'
python3 scripts/cover_series.py show --id <系列id>
```

系列字段：`look`（一句英文描述整体质感）、`main_text` / `accent_text` / `accent_mark`（普通行、强调行怎么画）、`stamp_text` / `stamp_style`（印章）、`person_style`（人怎么处理，如白边抠像）、`palette_text`、`avoid`。每次新定稿用 `add-reference` 放到最前，构建器总拿最新一张当 Image 1。案例见 [paper_print_series_showcase.md](paper_print_series_showcase.md)。

登记后可以用 `feed_preview.py --series <id>` 把新封面和系列里的前几期放在同一个主页格子里看。

## 代码保底（只在 Codex 和 API 都不能生图时）

```bash
python3 scripts/code_cover.py --ratio 3:4 --out "$WORKDIR/code_3x4.png" \
  --line '<第一行>' --line '<第二行>' --accent-line 2 --stamp '<印章字>' \
  --photo '<本人照片或抠好的透明 PNG>' --hero '<主物图>' [--series-file "$VIDEO_COVER_HOME/series/<id>/series.json"]
```

macOS 上普通照片会自动用系统自带的 Vision 抠图（`scripts/cutout.swift`，不用装东西）。交付时如实说明这是代码拼版，以及它的弱点；照片两侧和底部的硬切边要放到画面外或被卡片挡住。

参数：`--layout person-right|person-left` 换人物左右；`--hero-mark x,y,w,h`（主物图上的比例坐标）画红蜡笔圈，`--hero-note` 写一句手写批注；`--paper/--ink/--accent/--mark` 覆盖配色；`--font` 指定中文字体（也可设环境变量 `COVER_FONT`）。

已知弱点（交付时如实告诉用户）：

- 人只能站着，做不出举着、指着主物的动作。
- 截图当主物，缩到 240px 宽基本看不清。
- 纸纹和印刷感是程序模拟的，比生成图平。
- 普通照片抠图依赖 macOS 自带的 Vision；其他系统要自己准备透明 PNG。
