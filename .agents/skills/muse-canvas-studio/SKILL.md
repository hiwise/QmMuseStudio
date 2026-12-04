---
name: muse-canvas-studio
description: "QmMuseStudio 无限画布 × 全能参考工作台 × Codex 的完整视频生产流程：在画布上选材和分组，用 muse_canvas.py 导出项目包，用 /studio 或 muse_studio.py 精修提示词并生成，最后把结果推回画布节点。用于用户要在本机用 Codex 控制无限画布和 Muse 工作台做短视频、广告、产品演示、口播或系列镜头时。"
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

# 无限画布 × 全能参考工作台

这套流程解决三件事：

1. **在画布上做视觉决策**：选角色、场景、风格、运镜和结果。
2. **在工作台里做单镜精修**：写六段式提示词、排参考顺序、提交和验收。
3. **让 Codex 做编排**：读画布、导出项目包、生成、轮询、抽帧、回推，不靠手工搬文件。

三层职责不要混：

| 层 | 负责 | 不负责 |
|---|---|---|
| 无限画布（`metadata.qmmuse.canvas_entry`） | 视觉选材、镜头分组、结果回看、素材迭代 | 可靠保存最终提示词、任务队列 |
| 网页工作台（`metadata.qmmuse.studio_entry`） | 单镜精修、锚点、参考顺序、手动生成 | 自由画布式选材 |
| Codex + CLI | 项目包、批量提交、轮询、下载、抽帧、回推 | 替用户做最终审美判断 |

服务地址统一由 frontmatter 的 `metadata.qmmuse` 声明：`canvas_entry`、`studio_entry`、`canvas_cli`、`studio_cli`。正文不重复端口字面量；地址变更只改 frontmatter。

**命令书写约定（跨平台）**：下面所有命令都写成**单行**，不使用任何续行符（PowerShell 的 `` ` `` 与 bash 的 `\` 互不兼容，单行是两边都能直接粘贴的唯一写法），路径一律用正斜杠。`python` 由安装器保证指向已激活的虚拟环境。

## 先检查

```bash
python tools/muse_canvas.py doctor --json
python tools/muse_studio.py doctor --json
```

服务没起来时先启动。这一步是宿主相关的，不属于 skill 契约：Windows 用仓库自带的 `start.ps1`；Linux / macOS 用安装器提供的启动命令。端口以 frontmatter 的 `studio_entry` / `canvas_entry` 为准。

必须满足：

- `canvas_ok: true`
- `canvas_page_open: true`
- `muse2api_ok: true`

画布页面必须保持打开。页面关闭或 WebSocket 断开时，`export`/`push`/`import` 会失败；先让用户打开 `metadata.qmmuse.canvas_entry`，不要绕过去改 `canvas-data`。

## 画布约定

Codex 先运行：

```bash
python tools/muse_canvas.py board --json
```

### 镜头分组

- 一个分组 = 一个镜头。
- 标题以 `镜头01`、`分镜 2`、`Shot 03`、`Scene 4` 之类开头。
- 分组里放本镜的参考图、参考视频、音频、剧本文档。
- 同一个分组里放一个文本节点，标题包含 `提示词` / `Prompt` / `分镜` / `脚本`，正文写这一镜的最终提示词。
- 没有文本节点时，导出会留下空的 `MUSE-PROMPT` 区块，后续用 `project prompt` 写入。

### 项目锚点

- 不在镜头分组里的图片/视频/音频，会作为项目锚点，自动加到每一镜。
- 特别适合放：角色三视图、服装定妆、场景空间、风格板。
- 非镜头分组也会被当作锚点分组；组名会参与用途推断（角色/场景/风格/运镜/声音/剧本）。
- 锚点 + 单镜参考最多 10 个。重复素材不要堆，模型注意力会被挤掉。
- 锚点图只能由 `muse_studio.py image`（MUSE2API `muse-image`）生成；禁止 Codex `image_gen`。导入前检查 `project.json > anchors[].source.tool`，发现 `image_gen` 立即隔离。

### 参考顺序

默认顺序：

1. 首帧 / 上一镜最后一帧
2. 角色锚点
3. 场景锚点
4. 风格锚点
5. 运镜参考
6. 音频参考
7. 剧本 / 文档

提示词里的 `[图1]`、`[视频1]`、`[音频1]`、`[文档1]` 按同类出现顺序编号。写了几个编号，就要有对应素材。

## 标准流程

### 1. 画布选材

让用户在画布上完成：

- 新建或切换项目；
- 把角色、场景、风格参考放到画布；
- 用 `镜头01 ...`、`镜头02 ...` 分组；
- 每组放一个提示词文本节点；
- 结果节点留在组内，方便下一轮对比。

Codex 不替用户乱删节点。只做读取、导出和回推。

### 1.1 自动搭建画布（项目包 → 画布）

当分镜和提示词已经在项目包里，可以直接反向导入当前画布：

```bash
python tools/muse_canvas.py import --project my-project --dry-run --json
python tools/muse_canvas.py import --project my-project --json
```

- 每镜创建一个真实分组，组内放提示词文本和一个“镜头卡片”。
- 锚点和镜头参考中的图片/视频会上传并加入对应分组；音频/文档暂不建节点。
- 同名分组已存在时拒绝导入。先让用户删除旧分组，或换空画布。
- `--no-refs` 只搭结构和提示词。
- `--anchors-only` 只补项目锚点，不动已有镜头分组。
- 画布必须停在具体项目（`/canvas/<id>`），否则 `hasCanvas` 为 false。

### 2. 导出项目包

```bash
python tools/muse_canvas.py export --slug my-project --duration 10 --size 16:9 --force --json
```

默认输出到 `workbench-data/projects/<slug>/`：

```text
my-project/
  project.json
  studio-project.json
  board.md
  refs/
  shots/
    shot-01.md
    shot-02.md
```

两种消费方式：

- **CLI 生成**：`project.json` + `refs/` + `shots/*.md`，直接用 `muse_studio.py project video`。
- **浏览器工作台**：把 `studio-project.json` 通过 `/studio` 的“导入项目”载入，得到镜头结构、六段式字段和最终提示词；参考图/视频/音频不会嵌入 JSON，需要从 `refs/` 重新选择上传。

只导出画布当前选区：

```bash
python tools/muse_canvas.py export --selected --slug my-project --force
```

只导出指定节点/分组：

```bash
python tools/muse_canvas.py export --ids "group-01,group-02" --slug my-project --force
```

### 3. 检查项目包

```bash
python tools/muse_studio.py project list
python tools/muse_studio.py project show my-project --json
```

重点看：

- 镜头数量是否正确；
- 每镜参考顺序和用途；
- `prompt_tokens` 是否与素材对应；
- `MUSE-PROMPT` 是否为空；
- 时长/画幅是否符合预期。

### 4. 写最终提示词

可以直接编辑：

```text
workbench-data/projects/my-project/shots/shot-01.md
```

只改 `<!-- MUSE-PROMPT:START -->` 和 `<!-- MUSE-PROMPT:END -->` 之间。也可以让 CLI 写：

```bash
python tools/muse_studio.py project prompt my-project --shot 1 --prompt-file ./shot-01-prompt.txt
```

提示词按六段式组织；需要方法论时加载 `muse-video-prompt`。需要前期策划时先加载 `muse-video-preproduction`。

### 5. dry-run

```bash
python tools/muse_studio.py project video my-project --shot 1 --dry-run --json
```

确认：

- 提示词非空；
- 参考数量 ≤10；
- 单文件 ≤约 40 MiB，总量 ≤约 100 MiB；
- 时长是 5/6/8/10 秒；
- 画幅是 16:9 / 9:16 / 1:1 / 4:3 / 3:4。

### 6. 用户确认后提交

真实提交会消耗 Muse 额度。没有用户明确确认，不执行。

```bash
python tools/muse_studio.py project video my-project --shot 1 --wait --out ./workbench-data/projects/my-project/output --json
```

提交后保存 `task_id`。如果命令超时或进程退出：

```bash
python tools/muse_studio.py task <task-id> --wait --download
```

**绝不重新提交。** 先按 task id 查询；只有确认任务不存在时才讨论重试。

### 7. 验收

```bash
ffprobe -v error -show_entries format=duration,size -show_entries stream=codec_name,width,height -of json ./workbench-data/projects/my-project/output/<clip>.mp4
```

抽帧：

```bash
python bin/extract_frames.py ./workbench-data/projects/my-project/output/<clip>.mp4 3
```

`bin/extract_frames.py` 随本 skill 自带（`muse-canvas-studio/bin/extract_frames.py`），只依赖 `ffprobe` 与 `ffmpeg`，不跨 skill 引用路径。命令中的 `bin/` 相对本 skill 目录解析。

检查人物、服装、场景、手部、文字、水印、闪帧、跳切。音频、口型、动作连贯性必须让用户终验。

### 8. 回推画布

```bash
python tools/muse_canvas.py push --project my-project --shot 1 --file ./workbench-data/projects/my-project/output/<clip>.mp4 --title "镜头01 结果 v1" --json
```

回推会在画布当前项目中创建结果节点，默认放在画布内容右侧，不会自动加入镜头分组；需要时在画布上把它拖进对应镜头组。`push` 默认要求项目和画布项目一致；跨项目时用 `--allow-other-project`，但要先确认。

### 9. 下一镜

1. 用户在画布看结果，决定保留/重跑/换参考。
2. 需要承接时，把上一镜最后一帧或整段视频放进下一镜分组。
3. 人物/服装/场景关键词逐字复用。
4. 重复 dry-run → 确认 → 提交。

## 长片

- 单段上限约 10 秒。
- 按节拍拆段，每段只承担 1 个情绪转折或 2-3 个动作。
- 第 2 段起用上一段最后一帧作首帧参考，或整段视频作运镜参考。
- 每段单独生成、单独验收、单独回推画布。
- 最后用 ffmpeg 拼接；不同尺寸/编码先统一转码。

## 红线（强制）

以下 9 条是硬约束，违反即中止。本 skill 会被单独分发，根 `AGENTS.md` 不一定随行，所以这里完整自包含。

**生图**

1. 角色三视图、定妆照、场景图、风格板、首帧、分镜图，必须通过本地 MUSE2API 的 `muse-image` 生成：`python tools/muse_studio.py image ...`。
2. 禁止调用 Codex 自带 `image_gen` / `image_gen.imagegen`，也禁止任何非 Muse 的生图工具替代。
3. `project.json > anchors[].source.tool` 必须是 `muse-image`。发现 `image_gen` 立即隔离并从 `anchors` 移除，不得提交视频任务。
4. 锚点图必须由 `muse-image` 生成；导入项目包前先校验 `anchors[].source.tool`。

**视频**

5. 未经用户明确确认，不提交真实视频任务，不消耗 Muse 额度。
6. 不自动重试已提交任务；超时只按 task id 查询。
7. 不承诺锁脸，不承诺跨段一致。

**画布**

8. 不直接修改 `canvas-data` 底层数据；只用画布工具（`tools/muse_canvas.py`）或页面操作。
9. 画布页面必须打开，才能执行 `export` / `push` / `import`。

## Codex 操作纪律

1. 先 `doctor`，再 `board`；不要在页面没开时猜节点。
2. 画布是视觉真相，`project.json` 是执行清单；两边不一致时先重新导出。
3. 不直接改 `canvas-data` 里的底层数据；用画布工具或页面操作。
4. 不把 `.env`、Cookie、API Key、客户隐私放进 `refs/` 或提示词。
5. 不承诺锁脸，不保证跨段一致；这是模型能力边界。
6. 没有用户确认，不调用真实视频生成。
7. 超时只按 task id 查询，不重复提交。
8. 不看片不说“成片可用”；抽帧只能证明抽到的帧，不证明全片。

## 常见故障

| 现象 | 处理 |
|---|---|
| `canvas_page_open: false` | 打开 `metadata.qmmuse.canvas_entry`，刷新页面，再跑 `doctor` |
| `画布工具 ... CANVAS_NOT_OPEN` | 页面 WebSocket 断开；刷新画布页面，不要重启数据服务 |
| 导出没有镜头 | 分组标题改成 `镜头01 ...` / `Shot 01 ...`，或加 `--all-groups` |
| 提示词为空 | 在组内加文本节点，标题含“提示词”，或用 `project prompt` 写入 |
| 参考图下载 404 | 节点存储键失效；在画布重新上传/生成，再导出 |
| `参考素材最多 10 个` | 删掉重复锚点，或把镜头拆细 |
| 任务超时 | 按 task id 查询；不要重新提交 |
| 回推后找不到节点 | 确认画布项目一致；用 `board` 查最新节点 |

## 相关文件

- `tools/muse_canvas.py`（`metadata.qmmuse.canvas_cli`）：画布读取、导出、回推
- `tools/muse_project.py`：项目包与参考排序
- `tools/muse_studio.py`（`metadata.qmmuse.studio_cli`）：工作台 CLI、提交、轮询、下载
- `bin/extract_frames.py`：本 skill 自带的抽帧自查脚本
- `.agents/skills/muse-reference-studio/SKILL.md`：项目锚点与生成总编排
- `.agents/skills/muse-video-prompt/SKILL.md`：六段式提示词
- `.agents/skills/muse-video-preproduction/SKILL.md`：前期策划与分镜
- `docs/MUSE-STUDIO.md`：工作台完整说明
- `canvas-data/README.md`：无限画布本地渠道
