---
name: muse-video-prompt
description: "Muse 视频提示词与单段验证工作流（适配本地 MUSE2API）：六段式提示词 → 有序多模态参考 → 生成 → 抽帧验证 → 长片拼接。用于把创意变成可执行的 Muse Video 提示词；不承诺锁脸，不替代实际渲染工具。"
version: 1.0.0
license: MIT
platforms: [windows, linux, macos]
metadata:
  qmmuse:
    canvas_entry: http://127.0.0.1:17371
    studio_entry: http://127.0.0.1:18610/studio
    canvas_cli: tools/muse_canvas.py
    studio_cli: tools/muse_studio.py
    requires:
      python: ">=3.10"
      packages: [requests]
      binaries: [ffmpeg, ffprobe]
      services: [studio_entry, canvas_entry]
---

# Muse Video Studio — 内置视频实战工作流

## Purpose
Muse 内置视频（Muse Video）从提示词到成片的完整闭环：写提示词、生成、长片分段拼接、抽帧验证。不做锁脸承诺；需要锁脸的线走 Seedance 第三方。

## 入口与命令约定

服务地址统一由 frontmatter 的 `metadata.qmmuse` 声明：`canvas_entry`、`studio_entry`、`canvas_cli`、`studio_cli`。正文不重复端口字面量；地址变更只改 frontmatter。

**命令书写约定（跨平台）**：所有命令都写成**单行**，不使用任何续行符（PowerShell 的 `` ` `` 与 bash 的 `\` 互不兼容，单行是两边都能直接粘贴的唯一写法），路径一律用正斜杠。`python` 由安装器保证指向已激活的虚拟环境。

## Workflow
1. **镜头设计**（可选上游）：复杂镜头先用 `cinematic-shot-design` 做导演风格匹配与镜头决策，其输出的可执行 prompt 直接作为本流程的提示词素材。简单需求跳过。`cinematic-shot-design` 本项目不存在，缺失时按 `LOCAL-INTEGRATION.md` 的人工审片流程自己过一遍镜头决策。
2. **写提示词**：按 `references/prompt-template.md` 六段式模板写；`cinematic-shot-design`（本项目不存在，缺失时按 `LOCAL-INTEGRATION.md` 的人工审片流程）的输出按模板字段归位。用户定稿后原样交给本地 MUSE2API（推荐 `python tools/muse_studio.py video ...` 或网页 `metadata.qmmuse.studio_entry`），不擅自改写、扩写。对白默认项见 `references/dialogue.md`，单独标注后附加。
3. **生成**：纯文本优先；要用参考素材时，先确认文件可读，并按 `[图N]` / `[视频N]` / `[音频N]` / `[文档N]` 在提示词里说明用途。本地 MUSE2API 已支持图片、视频、音频、文档参考；CLI 会转成 data URL，因此不再受文件名限制。能力边界与本地差异见 `references/model-notes.md` 和 `LOCAL-INTEGRATION.md`。
4. **长片（>10 秒）**：按节拍拆成多段，每段一个独立提示词；本地 API 不暴露 `resume_from_snapshot_id`，后一段应使用前一段的最后一帧或整段结果视频作为参考，并逐字复用人物/场景描述；最后 ffmpeg 拼接。见 `references/stitch-workflow.md`。
5. **验证**：每段用 `bin/extract_frames.py` 抽帧自查；如果环境里有 `ai-director-video-review`（本项目不存在，缺失时按 `LOCAL-INTEGRATION.md` 的人工审片流程），按单条/多版本/连续镜头模式审片，否则按 `LOCAL-INTEGRATION.md` 的检查清单人工审片。音频、口型、动态连贯性我看不见听不见，必须明说、交用户终验。
6. **沉淀**：每个实验写一张案例卡进 `references/cases/`（提示词要点、结果、偏差、教训）。

## 相关 Skills
- 上游（生成前）：`cinematic-shot-design` —— 电影镜头设计与导演风格匹配，输出可执行 prompt。（本项目不存在，缺失时按 `LOCAL-INTEGRATION.md` 的人工审片流程）
- 下游（生成后）：`ai-director-video-review` —— AI 导演审片：技术完整性、连续性、生成痕迹检查，输出发布结论与返修方案。（本项目不存在，缺失时按 `LOCAL-INTEGRATION.md` 的人工审片流程）
- 链路见 `references/integration.md`。
- 本地编排：`muse-reference-studio` —— 统一处理项目锚点、多模态参考、`/studio` 与 CLI；先读它的 `SKILL.md`。

## Output Contract
- 成片视频文件（`workbench-data/outputs/`）；长片额外交付拼接版，保留分段文件。
- 抽帧自查结论：哪些吃进了提示词、哪些偏了、偏差原因推测。
- 明确列出需用户终验的项（音频、口型、动态细节），不含糊。

## 红线（强制）

以下 9 条是硬约束，违反即中止。本 skill 会被单独分发，根 `AGENTS.md` 不一定随行，所以这里完整自包含。

**生图**

1. 角色三视图、定妆照、场景图、风格板、首帧、分镜图，必须通过本地 MUSE2API 的 `muse-image` 生成：`python tools/muse_studio.py image ...`。
2. 禁止调用 Codex 自带 `image_gen` / `image_gen.imagegen`，也禁止任何非 Muse 的生图工具替代。
3. `project.json > anchors[].source.tool` 必须是 `muse-image`。发现 `image_gen` 立即隔离并从 `anchors` 移除，不得提交视频任务。
4. 锚点图必须由 `muse-image` 生成；提交视频前先校验 `anchors[].source.tool`。

**视频**

5. 未经用户明确确认，不提交真实视频任务，不消耗 Muse 额度。
6. 不自动重试已提交任务；超时只按 task id 查询。
7. 不承诺锁脸，不承诺跨段一致。

**画布**

8. 不直接修改 `canvas-data` 底层数据；只用画布工具（`tools/muse_canvas.py`）或页面操作。
9. 画布页面必须打开，才能执行 `export` / `push` / `import`。

## Operating Rules
1. 所有回复用简体中文。
2. 提示词以用户定稿为准；我写的版本先给用户看，确认后再跑。
3. 不承诺人物锁脸、不保证参考图一定像——这是模型能力边界（见 `references/consistency.md`），动手前先说。
4. 单条 10 秒是硬上限；用户要更长，主动给分段拼接方案，不只丢一条 10 秒。
5. CLI 用 data URL 上传参考素材；如果绕过 CLI 直接操作上游网页，仍使用 ASCII 文件名。提交前确认文件存在、类型正确、单文件不超过约 40 MiB、总量不超过约 100 MiB。
6. 每次生成后必须抽帧看过再交付；没看过的片子不说"没问题"。
7. 任何情况下不编造画面/声音细节——没验过的就说没验过。
