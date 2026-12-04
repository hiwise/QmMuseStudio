# Muse 全能参考工作台

QmMuseStudio 的 `/studio` 是面向 Muse 视频生产的本地工作台。它不替代 `muse2api` 管理页和无限画布，而是把“前期策划 → 提示词 → 多模态参考 → 生成 → 验收 → 长片拼接”串成一条可执行链路。

## 入口

| 入口 | 地址/命令 | 用途 |
|---|---|---|
| 网页工作台 | `http://127.0.0.1:18610/studio` | 项目、镜头、锚点、参考素材、生成与结果 |
| muse2api 管理页 | `http://127.0.0.1:18610/admin` | 账号池、Cookie、任务、媒体库、接口测试 |
| 无限画布 | `http://127.0.0.1:17371` | 视觉选材、镜头分组、结果回看 |
| CLI | `python tools/muse_studio.py` | agent 可调用的提交/轮询/下载/提示词检索 |
| 画布桥接 | `python tools/muse_canvas.py` | 读取画布、导出项目包、回推结果节点 |

启动全部服务：

```powershell
powershell -ExecutionPolicy Bypass -File start.ps1
```

只启动 muse2api：

```powershell
.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 18610
```

## 安装的项目级 skills

技能位于 `.agents/skills/`，只在本项目生效。

| Skill | 来源 | License | 职责 |
|---|---|---|---|
| `muse-reference-studio` | 本项目新增 | MIT | 总编排：锚点、多模态参考、CLI/网页、生成与验收 |
| `muse-canvas-studio` | 本项目新增 | MIT | 无限画布 × 工作台：镜头分组、导出、生成、回推 |
| `muse-video-preproduction` | `LuoJiangYong/muse-video-skill` | MIT | 前期策划、剧本、分镜、角色卡、Creative Package |
| `muse-video-prompt` | `masonmosen/muse-video-prompt-skill` | MIT | 六段式提示词、单段生成、抽帧验证 |

推荐路由：

1. 用户要“策划/写脚本/画分镜” → `muse-video-preproduction`
2. 用户要“改提示词/解释为什么不像” → `muse-video-prompt`
3. 用户要“在画布上选好了/导出/回推结果” → `muse-canvas-studio`
4. 用户要“直接生成/用参考图或参考视频/管理镜头” → `muse-reference-studio`

## 无限画布协作

无限画布负责视觉决策，`/studio` 负责单镜精修，Codex 负责编排。画布页面必须保持打开；关闭页面后，`export` 和 `push` 会失败。

### 画布约定

- 一个分组 = 一个镜头，标题以 `镜头01`、`分镜 2`、`Shot 03`、`Scene 4` 开头。
- 组内放本镜参考素材；放一个标题含“提示词”/`Prompt`/“分镜”/“脚本”的文本节点，正文就是最终提示词。
- 不在镜头分组里的素材作为项目锚点，自动带到每一镜；适合角色三视图、场景、风格板。
- 锚点图必须由 `muse_studio.py image`（MUSE2API `muse-image`）生成；禁止 Codex `image_gen`。发现 `anchors[].source.tool == "image_gen"` 立即隔离并从 `anchors` 移除。
- 锚点 + 单镜参考最多 10 个；参考顺序按首帧、角色、场景、风格、运镜、声音、剧本排列。
- 结果节点留在组内，方便下一轮对比和“加入参考”。

### 导出

```powershell
.venv\Scripts\python.exe tools\muse_canvas.py doctor --json
.venv\Scripts\python.exe tools\muse_canvas.py board --json
.venv\Scripts\python.exe tools\muse_canvas.py export `
  --slug demo `
  --duration 10 `
  --size 16:9 `
  --force `
  --json
```

默认生成 `workbench-data/projects/<slug>/`：

```text
project.json
studio-project.json
board.md
refs/
shots/shot-01.md
```

`project.json` + `refs/` + `shots/*.md` 用于 CLI 生成；`studio-project.json` 可通过 `/studio` 的“导入项目”载入浏览器工作台，得到镜头结构、六段式字段和最终提示词。参考素材二进制不会写入 JSON，导入后需要从 `refs/` 重新选择上传。

只导出当前选区用 `--selected`；只导出指定节点/分组用 `--ids "group-01,group-02"`。

### 导入

如果提示词和分镜已经写在项目包里，可以反向导入当前画布：

```powershell
.venv\Scripts\python.exe tools\muse_canvas.py import --project wind-at-inn --dry-run --json
.venv\Scripts\python.exe tools\muse_canvas.py import --project wind-at-inn --json
```

- 每个镜头创建一个真实分组，组内放提示词文本和一个“镜头卡片”。
- 项目锚点和镜头参考中的图片/视频会上传并加入对应分组；音频/文档暂不建节点。
- 同名镜头分组已存在时会拒绝导入，避免重复；先删除旧分组或换空画布。
- `--no-refs` 只导入镜头结构和提示词，不上传参考素材。
- `--anchors-only` 只上传项目锚点，不动已有镜头分组；适合先搭分镜、后补角色/场景图。
- 导入后会把项目包的 `canvas.project_id` 更新为当前画布。
- 画布页面必须停在具体项目（URL 形如 `/canvas/<id>`），否则 `hasCanvas` 为 false。

### 精修与提交

```powershell
.venv\Scripts\python.exe tools\muse_studio.py project show demo --json
.venv\Scripts\python.exe tools\muse_studio.py project prompt demo `
  --shot 1 `
  --prompt-file .\shot-01-prompt.txt
.venv\Scripts\python.exe tools\muse_studio.py project video demo --shot 1 --dry-run --json
```

确认后再真实提交：

```powershell
.venv\Scripts\python.exe tools\muse_studio.py project video demo `
  --shot 1 `
  --wait `
  --out .\workbench-data\projects\demo\output `
  --json
```

超时只按 task id 查询，绝不重复提交。

### 回推

```powershell
.venv\Scripts\python.exe tools\muse_canvas.py push `
  --project demo `
  --shot 1 `
  --file .\workbench-data\projects\demo\output\<clip>.mp4 `
  --title "镜头01 结果 v1" `
  --json
```

回推会在画布当前项目中创建结果节点，默认放在画布内容右侧，不会自动加入镜头分组；需要时在画布上拖进对应镜头组。项目和画布项目不一致时，先确认再考虑 `--allow-other-project`。

## 网页工作台

网页与 `muse2api` 同源，共用浏览器里的 API Key（`localStorage` 的 `muse2api_key`）。不要把 Key 放进 URL、截图或提交到仓库。

建议使用顺序：

1. 在项目栏新建项目。
2. 添加上传项目锚点：角色三视图、场景、风格参考。
3. 在镜头栏新增镜头，写六段式字段或直接编辑最终提示词。
4. 上传本镜参考：首帧、角色、场景、风格、运镜视频、音频、剧本文档。
5. 选择 5/6/8/10 秒和 16:9 / 9:16 / 1:1 / 4:3 / 3:4 画幅。
6. 生成前看“参考顺序”和“预算提示”，再提交。
7. 任务完成后预览、下载；满意的结果可“加入参考”继续迭代。
8. 长片按镜头逐个生成，不要在一条提示词里塞完整故事。

网页的项目与参考素材保存在当前浏览器（IndexedDB）。清理浏览器站点数据会丢失本地项目；重要项目请导出/备份参考素材与提示词。

## CLI

### 检查服务

```powershell
.venv\Scripts\python.exe tools\muse_studio.py doctor
```

输出服务地址、key 掩码、浏览器状态与模型列表。不会打印完整 Key。

### 生成锚点图（muse-image）

角色三视图、定妆照、场景图、风格板一律走本地 MUSE2API，禁止 Codex 自带 `image_gen`：

```powershell
.venv\Scripts\python.exe tools\muse_studio.py image `
  --prompt-file plan\anchors\anchor-01-shenqing.txt `
  --size 16:9 `
  --name 沈青三视图 `
  --role character `
  --project wind-at-inn `
  --json
```

- `--ref` 可选，只接受图片，用于图生图。
- `--project` 生成后直接写入 `refs/` 和 `project.json > anchors`；`--shot` 改为登记到指定镜头。
- `--dry-run` 不提交；`--no-wait` 只入队。
- 超时后查询：`muse_studio.py image-task <task-id> --wait --download`。

### 提交单段

```powershell
.venv\Scripts\python.exe tools\muse_studio.py video `
  --prompt-file shots\shot-01.md `
  --ref refs\char-anchor.png `
  --ref refs\style-anchor.jpg `
  --ref refs\motion-reference.mp4 `
  --duration 10 `
  --size 9:16 `
  --wait `
  --out projects\demo\output
```

- `--prompt` 与 `--prompt-file` 二选一；`-` 表示从 stdin 读取。
- `--ref` 可重复；顺序决定 `[图N]`、`[视频N]`、`[音频N]`、`[文档N]` 的编号。
- `--duration`：`5`、`6`、`8`、`10`。
- `--size`：`16:9`、`9:16`、`1:1`、`4:3`、`3:4`。
- `--wait`：提交后等待，并默认下载 MP4；加 `--no-download` 只等待。
- `--dry-run`：只做文件/大小/提示词校验，不提交、不消耗额度。
- `--json`：机器可读输出。

示例：先 dry-run。

```powershell
.venv\Scripts\python.exe tools\muse_studio.py video `
  --prompt-file shots\shot-01.md `
  --ref refs\char-anchor.png `
  --duration 10 --size 9:16 --dry-run
```

### 查询/恢复任务

```powershell
.venv\Scripts\python.exe tools\muse_studio.py task <task-id>
.venv\Scripts\python.exe tools\muse_studio.py task <task-id> --wait --download
```

任务记录保存在 `workbench-data/tasks/<task-id>.json`；下载默认在 `workbench-data/outputs/`。提交后网络超时不要重新提交，先按 task id 查询。

### 检索提示词库

```powershell
.venv\Scripts\python.exe tools\muse_studio.py library --query "男友 POV" --limit 5
.venv\Scripts\python.exe tools\muse_studio.py library --category "多镜头" --limit 8
.venv\Scripts\python.exe tools\muse_studio.py library --json --query "古风" --limit 3
```

## 参考素材协议

本地 `POST /v1/videos` 的参考素材放在 `images` 数组，按顺序上传。提示词用同类序号引用：

```text
[图1] 锁定角色脸型、发型与服装；
[图2] 锁定场景布局与色调；
[视频1] 参考运镜速度、构图变化与剪辑节奏；
[音频1] 参考音色、语速与情绪；
[文档1] 是剧本与逐镜动作表。
```

规则：

- 最多 10 个；单个约 40 MiB；总量约 100 MiB。
- `[图N]`、`[视频N]`、`[音频N]`、`[文档N]` 按同类出现顺序编号。
- 首帧图放第一张；角色/风格锚点靠前；运动/音频参考靠后。
- 参考视频是运镜/节奏参考，不是直接剪辑素材。
- 参考音频不保证口型同步；台词以提示词文字为准。
- 不要上传含密钥、Cookie、账号或客户隐私的文件。

## 六段式提示词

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

写作纪律：

- 人物描述逐字复用，不要每段改写。
- 一条只写 2-3 个镜头；10 秒内塞太多动作会压缩、跳帧。
- 参考素材要写明“只参考哪一部分”。
- 对白短句优先；不要让模型编长台词。
- 不承诺锁脸、不保证跨段一致。

## 长片

1. 按节拍拆成 ≤10 秒段。
2. 第 2 段起，用上一段最后一帧或整段视频作参考。
3. 人物/服装/场景关键词逐字复用。
4. 各段 `ffprobe` 检查尺寸/编码。
5. 不同尺寸先统一转码，再 `ffmpeg concat`。
6. 每个段交界 ±1 秒抽帧检查换脸、服装跳变、场景断裂。

抽最后一帧：

```powershell
ffmpeg -y -sseof -0.2 -i segment-01.mp4 -frames:v 1 segment-01-last.png
```

## 验收

1. 任务状态是 `completed`/`succeeded`，不是只看 HTTP 200。
2. `result.url` 或 `url` 非空；下载文件非空。
3. 响应不是 HTML 错误页；扩展名以 `.mp4`/`.webm` 为主。
4. 有 `ffprobe` 时检查宽高、时长、音轨。
5. 抽帧检查人物、服装、场景、手部、文字、水印、闪帧、跳切。
6. 音频、口型、动作连贯性必须让用户终验。

“生成成功”不等于“画面正确”；“抽了三帧”不等于“全片没问题”。

## 常见错误

| 现象 | 原因 | 处理 |
|---|---|---|
| `401` | Key 未填写/错误 | 在 `/admin` 或 `/studio` 保存正确的 `MUSE2API_KEY` |
| `无法连接 127.0.0.1:18610` | 服务未启动 | 运行 `start.ps1` |
| `参考素材最多 10 个` | 超过本地限制 | 删除重复锚点，保留最关键的素材 |
| `参考素材总大小超过 100 MiB` | 素材过大 | 压缩图片/视频，或拆成多个镜头 |
| `视频生成成功但没有 URL` | 上游返回异常 | 查看任务 JSON 和管理页任务记录，不要重复提交 |
| 下载得到 HTML | 媒体地址错误/鉴权失败 | 检查 URL 与 key，使用 `/v1/media/...` 或任务返回地址 |
| 画面人物变了 | Muse 锁脸弱 | 减少镜头内动作、复用人物描述、换更清晰锚点；严重需求换模型 |
| 声音/口型不对 | 模型边界 | 写短台词、明确语气；必须用户终验 |
| 任务超时 | 上游排队/过载 | 按 task id 查询，等待或换账号；不要重复提交 |

## 相关文档

- `docs/PLAYBOOK.md`：从剧本、分镜、画布搭景到生成、验收、拼接交付的完整实操手册
- `README.md`：muse2api 网关、账号池、API 接口
- `canvas-data/README.md`：无限画布与本地渠道
- `.agents/skills/muse-reference-studio/SKILL.md`：总编排 skill
- `.agents/skills/muse-canvas-studio/SKILL.md`：无限画布 × 工作台 × Codex 流程
- `.agents/skills/muse-video-prompt/LOCAL-INTEGRATION.md`：提示词 skill 的本地差异
- `.agents/skills/muse-video-preproduction/LOCAL-INTEGRATION.md`：前期 skill 的交接方式
- `THIRD_PARTY_NOTICES.md`：第三方来源、作者与许可证
