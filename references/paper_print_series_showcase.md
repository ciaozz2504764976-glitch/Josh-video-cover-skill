# Showcase：米白纸印刷系列（一个 AI 教程系列的封面）

一个 AI 教程系列连续几期用同一套封面皮肤：米白棉纸、黑色油墨大字、钴蓝最大一行、红蜡笔划线、角上一个小印章，再加本人白边抠像和这一期的主物。下面两期已经发布。

| 一张自拍做表情包 | 一条指令做科普视频 |
| --- | --- |
| ![3:4](../assets/showcase/paper-series-selfie-stickers-3x4.jpg) | ![3:4](../assets/showcase/paper-series-skill-explainer-3x4.jpg) |
| ![4:3](../assets/showcase/paper-series-selfie-stickers-4x3.jpg) | ![4:3](../assets/showcase/paper-series-skill-explainer-4x3.jpg) |

## 为什么这几张成立

1. **标题就是口播开头。** 「复杂概念 / 一条指令做成 / 科普视频」压缩自开头“这些词你是不是也越听越懵……新名词直接变成讲解视频”。前两行交代对象，最后一行是结果，用最大的钴蓝字。
2. **一个一眼能懂的主物。** 片里用“新员工 + 工作手册”打比方，封面就只放那本芥末黄手册；另一期放 Q 版表情包贴纸。主物是比喻物或结果，不是界面截图。
3. **人有动作。** 本人把手册举向镜头，像在展示课本；视线和手把注意力带到主物和标题上。
4. **上一期定稿当风格参考（Image 1）。** 新一期只换文案、主物和构图，纸、字、配色和印章跟着系列走，老观众在主页格子里一眼认出是同一个系列。
5. **文案逐字写死，并点名易错字。** 提示词逐行写出每行的字、颜色和大小，并提醒“包 = 勹 包住 巳”这类容易画错的字。

## 返工记录

- **横版第一次字太小。** 当时手写的横版提示词只写了“左边约 55% 放标题”，模型给的字偏小。改用构建器的层级约束（标题块占画面 50–60%，宽度过半、高度约 75–80%）后重出，通过。
- **代码拼的保底版（API 余额为 0 那期）。** 纸纹、印刷字、蜡笔线都能拼出来，但人只能站着，没有举或指的动作；拿一张热力图截图当主物，缩到 240px 宽就看不清；红圈批注挨着截图里另一个数字，差点读错。所以代码出图只作最后的保底。

## 竖版提示词（选中的那张，参考图编号：Image 1 = 系列上一期定稿，Image 2 = 本人照片，Image 3 = 片中动画帧）

```text
Premium native 3:4 vertical Douyin cover, part of the same series as Image 1. Keep Image 1's series look: warm off-white textured paper, heavy black editorial display type printed in ink, the biggest line in cobalt blue with risograph texture, one red crayon underline, a small stamped ink label. Do not copy Image 1's stickers, photo layout or words — this one is a different composition.

Typography accuracy is critical: every title character must be a correct standard simplified Chinese character, especially 概, 令, 普, 频, 包 (包 = 勹 enclosing 巳).
Exact Chinese copy (render each exactly once, no other Chinese text anywhere):
- Line 1, black: 「复杂概念」
- Line 2, black: 「一条指令做成」
- Line 3, cobalt blue, the largest: 「科普视频」
- Small stamped label top-left: 「豆包工作台」

Composition (person-led):
- The man from Image 2 (same face, hair and white ribbed henley, photographic, natural calm confident expression) as a die-cut cutout with a thick white paper border, waist-up, standing in the lower right ~50% of the canvas height, one hand holding up a mustard-yellow hardcover handbook (plain cover, a small embossed line pattern, no text on it) toward the viewer like presenting a textbook.
- Title in the upper ~42%, left aligned, never covered by the person; red crayon underline under 「科普视频」.
- Lower left, overlapping slightly behind the man's elbow: a short vertical film strip of three 16:9 frames from the explainer animation (Image 3 style: bookshelf, the man pulling the yellow handbook, a finger sliding along book spines), printed like photo-booth prints, slightly curled, with a tiny white play triangle on the middle frame.
- One hand-drawn cobalt arrow from the film strip up toward 「科普视频」.
- Background: soft window light, fine halftone grain, gentle shadows under the cutout.

Palette: paper white, ink black, cobalt blue, mustard yellow only on the handbook, one small red. High contrast, tactile, premium, uncluttered; nothing cropped; no logos, watermark, app UI or extra text; readable as a small feed thumbnail.
```

v3 起，这种写法由构建器自动生成：登记系列（`cover_series.py register`），在 `analysis.json` 里写 `cover_scenes`（每条一句具体画面）和 `hero_action`，再用 `choose-title --line` 逐行登记文案。示例系列配置见 [series_example.json](series_example.json)。

## 适用范围

适合同一个账号连续做的教程、工具实测类系列。别人的系列只学方法：登记你自己的上期定稿、照片和印章，不要拿这里的脸、印章或文案当参考图。
