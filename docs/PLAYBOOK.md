# 从剧本到成片：Muse 全流程实战手册

这份手册回答一个问题：**如何只用 Codex + 无限画布 + 全能参考工作台，把一句创意做成可交付的成片。**

不追求一次生成完美。流程的核心是：**先定剧本和分镜，再定参考和提示词，单镜试跑，验收通过后再批量，最后拼接交付。**

## 0. 四个角色怎么分工

| 角色 | 入口 | 负责什么 | 不负责什么 |
|---|---|---|---|
| Codex | 当前对话 | 写剧本、拆分镜、改提示词、执行 CLI、轮询、抽帧、拼接 | 不替你决定审美，不擅自消耗额度 |
| 无限画布 | `http://127.0.0.1:17371` | 选素材、按镜头分组、放提示词文本、回看结果 | 不做批量生成，不保存项目包 |
| `/studio` | `http://127.0.0.1:18610/studio` | 单镜精修、参考排序、手动生成、结果预览 | 不替代画布的视觉整理 |
| MUSE2API | `http://127.0.0.1:18610` | 账号池、模型通道、任务与媒体库 | 不做创作决策 |

一句话记忆：**画布定“用什么”，工作台定“怎么生”，Codex 定“按什么顺序做完”。**

## 1. 开机自检

```powershell
powershell -ExecutionPolicy Bypass -File start.ps1
```

另开一个终端：

```powershell
.venv\Scripts\python.exe tools\muse_canvas.py doctor --json
.venv\Scripts\python.exe tools\muse_studio.py doctor
```

判定标准：

- `canvas_ok: true`，且 `canvas_clients >= 1`：画布服务与页面都连上了。
- `muse2api_ok: true`：视频通道正常。
- `project list` 能返回列表（可以为空）。

`canvas_page_open` 是页面心跳的辅助字段，最终以 `board` 能否读到实时节点为准：

```powershell
.venv\Scripts\python.exe tools\muse_canvas.py board --json
```

如果 `board` 只能返回 `"source": "offline"`，说明画布页面没连上，先打开 `http://127.0.0.1:17371` 并进入具体项目。

## 2. 第一步：剧本与分镜

不要在画布上一边想故事一边生成。先把“故事”变成“可执行的镜头表”。

在 Codex 里直接说：

> 用 `muse-video-preproduction` 给我做一条 30 秒短片。主题是……，受众是……，平台是竖屏。
> 输出到 `workbench-data/projects/<slug>/plan/`，包含四份内容：
> 1. 一句话创意与文学剧本；
> 2. 分镜表，每镜不超过 10 秒，标注景别、动作、台词；
> 3. 角色、场景、风格锚点清单；
> 4. 每镜的六段式提示词草稿。

建议的产出结构：

```text
workbench-data/projects/<slug>/plan/
  creative-package.md   创意、剧本、基调
  shots.md              分镜表与时长
  anchors.md            角色/场景/风格锚点清单
  prompts.md            每镜六段式提示词草稿
```

拆镜纪律：

- 单段 5 / 6 / 8 / 10 秒，**不要超过 10 秒**。
- 一镜只写 2-3 个动作节拍；10 秒塞 5 个动作一定压缩、跳帧。
- 台词用短句，一句不超过 12 个字；不要让模型编长台词。
- 人物外貌、服装、发型的关键词在每一镜**逐字复用**。
- 长片不是一条长提示词，而是多个可独立验收的短段。

## 3. 第二步：在画布上搭“可导出的现场”

导出器只认三种东西：**分组、参考素材、提示词文本节点**。

### 3.1 项目锚点放在镜头组外

适合放：角色三视图、场景全景、风格板、产品标准图。

这些素材会自动带入每一镜，不需要在每个镜头组里重复放。

**锚点来源红线**：角色三视图、定妆照、场景图、风格板必须用本地 MUSE2API 的 `muse-image` 生成，禁止 Codex 自带 `image_gen`。生成后直接登记到项目包：

```powershell
.venv\Scripts\python.exe tools\muse_studio.py image `
  --prompt-file plan\anchors\anchor-01-shenqing.txt `
  --size 16:9 `
  --name 沈青三视图 `
  --role character `
  --project wind-at-inn `
  --json
```

检查 `project.json > anchors[].source.tool` 必须是 `muse-image`。发现 `image_gen` 立即隔离并从 `anchors` 移除，不得进入视频生成。

### 3.2 一个分组 = 一个镜头

分组标题必须能被识别，推荐格式：

```text
镜头01 开场
镜头02 产品特写
镜头03 使用场景
```

也支持 `分镜 2`、`Shot 03`、`Scene 4`。标题不含这些词的分组默认不当镜头处理。

### 3.3 组内放两样东西

1. 本镜参考素材：首帧、角色补充图、场景补充图、运镜参考视频、音频、剧本文档。
2. 一个文本节点：标题包含“提示词”/`Prompt`/“分镜”/“脚本”，正文就是这一镜的最终提示词。

参考顺序就是提示词里的编号顺序：

```text
[图1] 首帧
[图2] 角色
[图3] 场景
[视频1] 运镜
[音频1] 音色
[文档1] 剧本
```

单镜参考 + 项目锚点合计最多 10 个，单文件约 40 MiB，总量约 100 MiB。

### 3.4 画布布局示意

```text
[角色三视图]   [场景全景]   [风格板]        ← 组外：项目锚点

┌─ 镜头01 开场 ──────────────────────┐
│ [首帧图] [角色图] [提示词文本节点] │
└────────────────────────────────────┘

┌─ 镜头02 产品特写 ──────────────────┐
│ [产品图] [运镜参考视频] [提示词文本] │
└────────────────────────────────────┘
```

## 4. 第三步：导出项目包

画布页面保持打开，然后：

```powershell
.venv\Scripts\python.exe tools\muse_canvas.py export `
  --slug my-film `
  --duration 10 `
  --size 9:16 `
  --force `
  --json
```

只导出当前选区：

```powershell
.venv\Scripts\python.exe tools\muse_canvas.py export --slug my-film --selected --force --json
```

只导出指定分组：

```powershell
.venv\Scripts\python.exe tools\muse_canvas.py export --slug my-film --ids "group-01,group-02" --force --json
```

产物：

```text
workbench-data/projects/my-film/
  project.json          CLI 使用的项目清单
  studio-project.json   可导入 /studio 的结构（不含参考图二进制）
  board.md              画布可读摘要
  refs/                 参考素材副本
  shots/shot-01.md      镜头提示词文件
  shots/shot-02.md
```

`studio-project.json` 只带镜头结构、字段和最终提示词，**不带参考图**。导入 `/studio` 后，需要从 `refs/` 重新选择上传参考素材。

### 反向导入：项目包 → 画布

如果剧本、分镜和提示词已经在项目包里，可以让 Codex 直接搭画布，不必手工拖节点：

```powershell
.venv\Scripts\python.exe tools\muse_canvas.py import --project my-film --dry-run --json
.venv\Scripts\python.exe tools\muse_canvas.py import --project my-film --json
```

每个镜头会生成一个真实分组，组内包含提示词文本和一张“镜头卡片”；项目锚点和镜头参考中的图片/视频会一并上传。同名分组已存在时会拒绝导入，先清理旧分组或换空画布。

只补锚点、不动已经搭好的分镜：

```powershell
.venv\Scripts\python.exe tools\muse_canvas.py import --project my-film --anchors-only --x 80 --y -420 --json
```

## 5. 第四步：检查项目包（必须过的门槛）

```powershell
.venv\Scripts\python.exe tools\muse_studio.py project show my-film --json
```

逐项检查：

- `shots` 数量等于分镜数量，标题和顺序正确。
- 每镜的 `refs` 顺序是“首帧 → 角色 → 场景 → 风格 → 运镜 → 声音 → 剧本”。
- 每镜 `final_prompt` 非空，且提示词里的 `[图N]`、`[视频N]` 与实际参考数量对得上。
- `settings.duration` 是 5 / 6 / 8 / 10，`settings.size` 是 `16:9` / `9:16` / `1:1` / `4:3` / `3:4`。
- `refs/` 里的文件都存在且不是 0 字节。

发现缺素材，补到画布对应分组后重新 `export --force`，不要在项目包里手工塞文件。

## 6. 第五步：提示词定稿

可以直接改 `shots/shot-01.md` 的 `MUSE-PROMPT:START/END` 区块，也可以用 CLI 写回：

```powershell
.venv\Scripts\python.exe tools\muse_studio.py project prompt my-film `
  --shot 1 `
  --prompt-file .\prompt-01.txt
```

六段式模板：

```text
[9:16 竖屏 / 10 秒 / 夜晚便利店门口，男生回头]
主体：22 岁亚洲男性，短黑发，灰连帽卫衣，黑色工装裤，银色耳钉。
动作/节拍：0-2 秒推门出店；2-5 秒停步抬头；5-10 秒看向镜头并后退半步。
场景/光影：便利店冷白灯从左侧打亮脸，街道钠灯暖橙作轮廓光，轻微雨雾。
镜头：中景转近景，稳定器缓慢前推，最后 1 秒轻微手持；不要快速摇镜。
声音：雨声、门铃、远处车流；男生低声说“你先走”，语气克制。
参考说明：[图1] 锁角色脸型与服装，[图2] 锁便利店外观，[视频1] 参考前推速度。
限制：不要换脸、不要变装、不要多余手指、不要字幕、不要水印、不要跳切。
```

写作纪律：

- 一条只写 2-3 个动作节拍。
- 参考素材要写明“只参考哪一部分”，不要笼统写“参考图1”。
- 负面约束单独成段，写具体：换脸、变装、多指、字幕、水印、闪帧。
- 不承诺锁脸，不保证跨段完全一致；重要项目用更强锚点和更短镜头降低风险。

## 7. 第六步：dry-run

```powershell
.venv\Scripts\python.exe tools\muse_studio.py project video my-film `
  --shot 1 `
  --dry-run `
  --json
```

确认输出里：

- `refs` 数量和顺序正确；
- `prompt_chars` 不是 0，也不是把整份分镜表塞进一镜；
- `duration` / `size` 正确；
- 明确显示“未提交”。

dry-run 不消耗额度，**每次改完提示词或参考都要重跑一次**。

## 8. 第七步：真实生成（需要你明确确认）

只有你明确说“可以生成”，Codex 才执行这一条：

```powershell
.venv\Scripts\python.exe tools\muse_studio.py project video my-film `
  --shot 1 `
  --wait `
  --out .\workbench-data\projects\my-film\output `
  --json
```

纪律：

- 提交后立刻保存 `task_id`。
- 超时只按 task id 查询，**绝不重复提交**。
- 一次只跑一个镜头，验收通过再跑下一镜。
- 失败先看任务 JSON 和管理页，不盲目重试。

超时恢复：

```powershell
.venv\Scripts\python.exe tools\muse_studio.py task <task-id> --wait --download
```

## 9. 第八步：验收

三层验收，缺一不可。

### 9.1 文件层

```powershell
ffprobe -v error -show_entries format=duration,size -show_entries stream=codec_type,width,height,r_frame_rate -of json .\workbench-data\projects\my-film\output\shot-01.mp4
```

检查：时长接近设定值、宽高正确、有音轨、文件不是几 KB 的错误页。

### 9.2 抽帧层

```powershell
.venv\Scripts\python.exe .agents\skills\muse-video-prompt\bin\extract_frames.py .\workbench-data\projects\my-film\output\shot-01.mp4 3
```

看首帧、中段、尾帧，重点检查：

- 脸型、发型、服装是否跳变；
- 手部、牙齿、文字是否崩坏；
- 有没有水印、字幕、闪帧、黑帧；
- 动作是否被压缩或跳切。

### 9.3 人工终验

音色、口型、情绪、节奏、品牌调性必须你来判断。Codex 只能报告“技术上成功”，不能替你判断“画面是否可用”。

不合格就改提示词或换锚点，生成 `v2`，不要覆盖上一版。

## 10. 第九步：回推画布

```powershell
.venv\Scripts\python.exe tools\muse_canvas.py push `
  --project my-film `
  --shot 1 `
  --file .\workbench-data\projects\my-film\output\shot-01.mp4 `
  --title "镜头01 结果 v1" `
  --json
```

回推节点默认出现在画布内容右侧，**不会自动加入镜头组**。需要时在画布上把它拖进对应分组，下一轮就能直接“加入参考”。

## 11. 第十步：拼接成片

先把所有片段统一成同一尺寸、帧率和音频参数，再拼接。不要直接拼不同尺寸的原始文件。

统一转码（以 1080×1920 / 30fps 为例）：

```powershell
ffmpeg -y -i .\output\shot-01.mp4 -vf "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30" -c:v libx264 -preset medium -crf 18 -c:a aac -b:a 192k -ar 48000 .\output\norm-01.mp4
```

生成拼接清单 `concat.txt`：

```text
file 'norm-01.mp4'
file 'norm-02.mp4'
file 'norm-03.mp4'
```

无损拼接：

```powershell
ffmpeg -y -f concat -safe 0 -i .\output\concat.txt -c copy .\output\final.mp4
```

如果 `-c copy` 后时间轴异常，改成重新编码：

```powershell
ffmpeg -y -f concat -safe 0 -i .\output\concat.txt -c:v libx264 -crf 18 -c:a aac -b:a 192k .\output\final.mp4
```

每个接缝前后各抽一帧，检查换脸、服装跳变、场景断裂。需要更顺的转场，再单独做 0.2-0.4 秒交叉淡化，不要指望模型自己接。

## 12. 交付清单

```text
workbench-data/projects/my-film/
  project.json
  studio-project.json
  board.md
  refs/
  shots/
  output/
    shot-01.mp4
    shot-02.mp4
    norm-01.mp4
    norm-02.mp4
    concat.txt
    final.mp4
```

交付前确认：

- `final.mp4` 能被 `ffprobe` 正常读取；
- 总时长、画幅、帧率符合平台要求；
- 没有水印、黑帧、明显跳切；
- 字幕/配音/音乐版权来源清楚；
- 保留每一镜的提示词和 task id，方便复现。

## 13. 故障速查

| 现象 | 先查什么 | 处理 |
|---|---|---|
| `board` 返回 `offline` | 画布页面是否打开 | 打开 `http://127.0.0.1:17371` 并进入项目 |
| 导出 0 个镜头 | 分组标题是否含“镜头/分镜/Shot/Scene” | 改分组标题，或加 `--all-groups` |
| 提示词里的 `[图2]` 对不上 | `refs` 顺序 | 回画布调整组内素材顺序，重新导出 |
| dry-run 报参考超限 | 锚点 + 单镜参考是否超过 10 个 | 删除重复素材，保留最关键锚点 |
| 任务一直排队 | 账号池/上游状态 | 查 `/admin` 任务记录，按 task id 等待，不重复提交 |
| 画面人物变了 | 锚点清晰度、镜头动作量 | 换更清晰正脸锚点，减少镜头内动作，缩短单段 |
| 拼接后音画不同步 | 各段编码参数不一致 | 全部重新统一转码后再拼 |

## 附：给 Codex 的导演指令模板

需要一条新片时，直接复制这段并补全信息：

> 用 `muse-canvas-studio` 和 `muse-video-preproduction` 帮我做一条视频。
> 主题：……；平台/画幅：……；总时长：……；风格：……；必须出现的角色/产品：……。
> 先输出剧本、分镜表和每镜六段式提示词到 `workbench-data/projects/<slug>/plan/`，不要直接生成。
> 我确认分镜后，再按画布导出、逐镜 dry-run、我确认后提交、抽帧验收、回推画布、最后拼接交付。
> 未经我明确确认，不得调用真实视频生成，不得重复提交任务。

