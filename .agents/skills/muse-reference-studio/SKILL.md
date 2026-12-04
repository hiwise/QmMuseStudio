---
name: muse-reference-studio
description: "QmMuseStudio 全能参考工作台编排 skill：把一句创意变成可执行的 Muse 视频，覆盖前期策划、分镜、六段式提示词、角色/风格/首帧/运镜/音频/文档等多模态参考、本地 MUSE2API 生成、任务轮询、抽帧验收与长片拼接。用于用户要在本机用 Muse 做短视频、广告、产品演示、口播、剧情片、系列镜头，或要管理项目锚点与参考素材时。"
version: 1.0.0
license: MIT
platforms: [windows, linux, macos]
metadata:
  qmmuse:
    canvas_entry: http://127.0.0.1:17371
    studio_entry: http://127.0.0.1:18610/studio
    canvas_cli: tools/muse_canvas.py
    studio_cli: tools/muse_studio.py
    prompt_library: vendor/muse-video-prompts/prompts.json
    requires:
      python: ">=3.10"
      packages: [requests]
      binaries: [ffmpeg, ffprobe]
      services: [studio_entry, canvas_entry]
---

# Muse 全能参考工作台

这个 skill 是 QmMuseStudio 的总编排层。它不重复造前期方法论，也不假装拥有不存在的渲染工具；它负责把已有能力串起来：

- 前期策划与分镜：`muse-video-preproduction`
- 六段式提示词与单段验证：`muse-video-prompt`
- 无限画布选材、镜头分组、导出与回推：`muse-canvas-studio`
- 项目锚点、多模态参考、提交、轮询、下载：本 skill
- 网页工作台：`metadata.qmmuse.studio_entry`
- 本地 CLI：`metadata.qmmuse.studio_cli`（`python tools/muse_studio.py`）

服务地址统一由 frontmatter 的 `metadata.qmmuse` 声明：`canvas_entry`、`studio_entry`、`canvas_cli`、`studio_cli`。正文不重复端口字面量；地址变更只改 frontmatter。

**命令书写约定（跨平台）**：下面所有命令都写成**单行**，不使用任何续行符（PowerShell 的 `` ` `` 与 bash 的 `\` 互不兼容，单行是两边都能直接粘贴的唯一写法），路径一律用正斜杠。`python` 由安装器保证指向已激活的虚拟环境。

## 先判断该用哪一层

| 用户意图 | 先加载/执行 | 说明 |
|---|---|---|
| “帮我策划一个广告/短片/产品演示”“写脚本”“画分镜”“做美术方向” | `muse-video-preproduction` | 产出 Creative Package，不渲染 |
| “把这段创意写成 Muse 提示词”“这条提示词怎么改”“为什么人物不像” | `muse-video-prompt` | 负责六段式提示词与单段验收 |
| “直接生成一条视频”“用这张角色图/这段运镜/这段音频做参考”“跑 3 个镜头” | 本 skill | 负责参考顺序、生成、轮询、下载 |
| “我想在网页里管理项目、锚点、镜头和结果” | 本 skill + `/studio` | 工作台优先 |
| “在无限画布上选好了，帮我导出并生成”“把结果放回画布” | `muse-canvas-studio` | 画布分组、项目包、回推节点 |
| “我要 30 秒/1 分钟长片” | 本 skill + `muse-video-prompt` | 自动拆成 ≤10 秒段，再拼接 |

如果用户只问概念，不要为了“显得完整”直接消耗生成额度。先给方案、提示词和素材清单，确认后再提交。

## 工作台入口

### 网页

入口见 frontmatter 的 `metadata.qmmuse.studio_entry`。

网页提供：

- 项目与镜头列表
- 项目级角色/风格锚点（每镜自动带入）
- 单镜参考素材台，支持图片、视频、音频、文档
- 六段式提示词合成与最终提示词编辑
- 时长/画幅设置、任务队列、结果预览
- 结果一键“加入参考”、下载、复制任务信息
- 205 条真实 Muse 提示词检索

API Key 与 muse2api 管理页共用浏览器 `localStorage`，不要把 key 写进 URL、截图或交付文件。

### CLI

如果服务没起来：Windows 用仓库自带的 `start.ps1`；Linux / macOS 用安装器提供的启动命令（端口以 `metadata.qmmuse.studio_entry` 为准）。

检查：

```bash
python tools/muse_studio.py doctor
```

## 标准生产流程

如果素材已经在无限画布上选好，先加载 `muse-canvas-studio`：

```bash
python tools/muse_canvas.py doctor --json
python tools/muse_canvas.py board --json
python tools/muse_canvas.py export --slug <project-slug> --force --json
```

画布分组标题用 `镜头01 ...` / `Shot 01 ...`；组内文本节点的标题包含“提示词”或 `Prompt`。未分组素材作为项目锚点，自动带入每一镜。导出后再按下面的流程精修和提交。

### 0. 建项目目录

推荐每个项目一个目录，参考素材和镜头文件分开：

```text
projects/<project-slug>/
  refs/
    char-anchor.png
    style-anchor.jpg
    scene-anchor.webp
    motion-reference.mp4
    voice-reference.mp3
    script.md
  shots/
    shot-01.md
    shot-02.md
  output/
  project-state.json
```

不要把 `.env`、Cookie、账号导出文件放进项目目录。

### 1. 写 Creative Package

有策划需求时先调用 `muse-video-preproduction`：

- 需求沟通：用途、平台、画幅、时长、人物、约束
- 剧本/节拍：按 ≤10 秒一段拆分
- 分镜：每镜一个镜头意图，不把整片压进一条提示词
- 角色卡/风格圣经：确定可复用的项目锚点
- 逐镜提示词：交给 `muse-video-prompt` 六段式整理

### 2. 固定项目锚点

项目级锚点每镜自动带入，优先放：

1. 角色正脸/三视图
2. 服装/造型细节
3. 场景空间关系
4. 色调/材质/镜头质感

首帧图放第一张；角色和风格锚点靠前；运动参考与音频参考放在后面。锚点不是越多越好，重复信息会挤占模型注意力。

### 2.1 素材来源红线

所有锚点图（角色三视图、定妆照、场景图、风格板、首帧）必须先由本地 MUSE2API 的 `muse-image` 生成：

```bash
python tools/muse_studio.py image --prompt-file <prompt.txt> --size 16:9 --name <名称> --role character --project <project-slug> --json
```

禁止调用 Codex 自带 `image_gen` 或任何非 Muse 生图工具。`project.json > anchors[].source.tool` 必须是 `muse-image`；发现 `image_gen` 立即隔离并从 `anchors` 移除，不得提交视频。

### 3. 写六段式提示词

最低可用结构：

```text
[画幅/时长/一句话场景]
主体：年龄、性别、外貌、服装、发型、配饰
动作/节拍：0-2 秒… 2-5 秒… 5-10 秒…
场景/光影：地点、时间、光源方向、色温、氛围
镜头：景别、机位、运镜、手持/稳定、禁止项
声音：环境音、拟音、对白（引号）、语气
参考说明：[图1] 锁角色，[图2] 锁场景，[视频1] 参考运镜
限制：不要换脸、不要变装、不要多指、不要水印/字幕…
```

规则：

- 人物描述在各段逐字复用；改写是变脸的第一诱因。
- 每条只写 2-3 个镜头；10 秒内塞太多动作会压缩、跳帧。
- 镜头语言具体到“低角度、50mm、缓慢推近、右移跟拍”，不要只写“电影感”。
- 对白用引号，短句优先；不要让模型自己编长台词。
- 参考素材在提示词里明确“只参考哪一部分”，不要把整张图当成全部答案。

### 4. 参考素材协议

本地 `/v1/videos` 的参考素材放在 `images` 数组，按数组顺序上传。提示词用同类序号指代：

```text
[图1] 是角色锚点：只参考脸型、五官比例、发型和服装；
[图2] 是场景锚点：只参考空间布局、墙面材质和窗外光线；
[视频1] 参考其镜头速度、构图变化和剪辑节奏；
[音频1] 参考音色、语速和情绪；
[文档1] 是逐镜动作表，不要照抄文档里的标题。
```

硬规则：

- 最多 10 个参考素材。
- 单文件不超过约 40 MiB；总量不超过约 100 MiB。
- `[图N]`、`[视频N]`、`[音频N]`、`[文档N]` 按同类出现顺序编号，不是全局编号。
- 首帧图片放第一张；角色/风格锚点靠前；运动/音频参考靠后。
- 不把同一个符号写成“参考这几张图”却只传一张；有几张就写几个编号。
- 参考视频不是“直接剪辑素材”，而是运镜/节奏/风格参考；最终以模型输出为准。
- 参考音频不保证口型同步；需要口播时把台词写进提示词，并让用户终验。
- 参考文档用于剧本/动作/镜头表；不要上传包含密钥、Cookie、客户隐私的文件。

### 5. 提交单段

先 dry-run，不消耗额度：

```bash
python tools/muse_studio.py video --prompt-file shots/shot-01.md --ref refs/char-anchor.png --ref refs/scene-anchor.jpg --ref refs/motion-reference.mp4 --duration 10 --size 9:16 --dry-run
```

确认后提交并等待：

```bash
python tools/muse_studio.py video --prompt-file shots/shot-01.md --ref refs/char-anchor.png --ref refs/scene-anchor.jpg --ref refs/motion-reference.mp4 --duration 10 --size 9:16 --wait --out projects/<project-slug>/output
```

CLI 会把任务记录写到 `workbench-data/tasks/<task-id>.json`，把视频下载到指定目录。视频通常 60–120 秒完成；不要因为页面等待太久就重复提交。

### 6. 查询与恢复

```bash
python tools/muse_studio.py task <task-id>
python tools/muse_studio.py task <task-id> --wait --download
```

提交后只认 task id。网络超时、页面刷新、进程退出都不构成“重新生成”的理由；先查询原任务。

### 7. 验收

最低验收：

1. 任务状态为 `completed` / `succeeded`，不是只看 HTTP 200。
2. `result.url` 或 `url` 非空，下载文件非空。
3. 响应不是 HTML 错误页；扩展名以 `.mp4` / `.webm` 为主。
4. 有 `ffprobe` 时检查宽高、时长、音轨。
5. 用抽帧脚本看开头、中段、结尾：

```bash
python bin/extract_frames.py projects/<project-slug>/output/<clip>.mp4 3
```

`bin/extract_frames.py` 随本 skill 自带（`muse-reference-studio/bin/extract_frames.py`），只依赖 `ffprobe` 与 `ffmpeg`，不跨 skill 引用路径。命令中的 `bin/` 相对本 skill 目录解析。

6. 检查人物、服装、场景、手部、文字、水印、闪帧、跳切。
7. 把音频、口型、动作连贯性明确交给用户终验。

不能把“生成成功”说成“画面正确”；不能把“抽了三帧”说成“全片没问题”。

### 8. 长片

单段上限约 10 秒。超过 10 秒：

1. 按节拍拆成 10 秒段；每段只承担 1 个情绪转折或 2-3 个镜头。
2. 第 1 段正常生成。
3. 从第 1 段最后 0.1–0.3 秒导出 PNG，作为第 2 段 `[图1]` 首帧参考；或把整段 MP4 作为 `[视频1]` 运动参考。
4. 人物/服装/场景关键词逐字复用。
5. 各段生成后 `ffprobe` 检查尺寸/编码；不同尺寸先统一转码。
6. 用 ffmpeg concat 拼接；不同编码不要直接 `-c copy`。
7. 在每个段交界 ±1 秒抽帧检查换脸、服装跳变、场景断裂。

抽最后一帧：

```bash
ffmpeg -y -sseof -0.2 -i segment-01.mp4 -frames:v 1 segment-01-last.png
```

## 参考角色与素材选择

| 角色 | 放什么 | 提示词写法 |
|---|---|---|
| 首帧 | 第一帧画面/上一段最后一帧 | `[图1] 作为严格首帧，开场构图与它一致` |
| 角色 | 正脸、三视图、定妆照 | `[图1] 只参考脸型/发型/服装，不参考背景` |
| 场景 | 空间、材质、窗外光线 | `[图2] 参考空间布局与光源方向，保持透视一致` |
| 风格 | 色调、胶片/数码质感、参考画面 | `[图3] 参考色调、对比度和镜头质感` |
| 运镜 | 参考视频 | `[视频1] 参考速度、构图变化和剪辑点` |
| 声音 | 参考音频 | `[音频1] 参考音色、语速、情绪；台词以文字为准` |
| 剧本 | 文档/分镜表 | `[文档1] 是动作与台词清单，按本镜编号执行` |

## 提示词库

内置 `vendor/muse-video-prompts/prompts.json` 的 205 条真实 Muse 提示词（CC BY 4.0）：

```bash
python tools/muse_studio.py library --query "男友 POV" --limit 5
python tools/muse_studio.py library --category "多镜头" --limit 8
```

用法：把它当结构参考，不要整段照抄后声称是原创。保留原作者与来源；需要交付时在项目文档里注明。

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

## 禁止事项

- 不承诺锁脸、不保证参考图一定像、不保证跨段一致。
- 不在视频任务超时后自动重新提交；先按 task id 查询。
- 不把包含密钥、Cookie、账号、客户隐私的文件放进 `refs/` 或提交给上游。
- 不把 `[图1]` 写成多张图的统称；编号必须和 `--ref` 顺序一致。
- 不把 30 秒创意硬塞进一条 10 秒提示词。
- 不看片就宣布“成片可用”。
- 不调用不存在的工具名；没有 `ai-director-video-review` 就用人工检查清单。

## 相关文件

- `muse-canvas-studio/SKILL.md`：无限画布选材、镜头分组、导出与回推
- `muse-video-preproduction/SKILL.md`：前期策划与分镜
- `muse-video-prompt/SKILL.md`：六段式提示词与单段验证
- `bin/extract_frames.py`：本 skill 自带的抽帧自查脚本
- `docs/MUSE-STUDIO.md`：工作台与 CLI 的完整说明
- `THIRD_PARTY_NOTICES.md`：上游作者、许可证与提示词库归属
