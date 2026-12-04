# 我用 Codex 搭了一条 Muse 视频流水线：从网页登录到无限画布

> 这次搭建没有从“写一个 Agent”开始，而是先解决三个基础问题：
>
> 1. Muse 的网页能力，怎么变成 Codex 能稳定调用的本地接口？
> 2. 剧本、分镜、六段式提示词这些方法，怎么固化成 Skill？
> 3. 选素材、按镜头分组、验收结果，在哪里做最顺手？
>
> 最后的答案是：**MUSE2API + `/studio` + 项目级 Skill + Infinite Canvas 无限画布**。

## 一、最后的成品长什么样

整套链路可以画成一张很简单的图：

```text
muse.ai 网页（登录态）
        │ Cookie
        ▼
MUSE2API（本地 18610）
  ├─ /admin      账号池和任务
  ├─ /v1         OpenAI 兼容接口
  └─ /studio     全能参考工作台
        ▲
        │
      Codex
        │
        ▼
Infinite Canvas（本地 17371）
        │
        └─ 画布选材 → 项目包 → 生成 → 回推结果
```

这里面用了两个主要开源项目：

- **MUSE2API**：`czg86389-hub/muse2api`，MIT 许可。把 muse.ai 网页能力封装成本地 OpenAI 兼容 API。
- **Infinite Canvas**：`basketikun/infinite-canvas`，MIT 许可。本地无限画布，负责视觉选材、镜头分组和结果回看。

如果按职责分，实际是四个角色：

- Codex：编排顺序、调用工具、轮询、抽帧、回推
- 无限画布：视觉选材、镜头分组、结果回看
- `/studio`：单镜精修、锚点、参考顺序和手动生成
- MUSE2API：账号池、模型通道、任务和媒体库

再加上四个项目级 Skill：

- `muse-video-preproduction`：创意、剧本、分镜、角色卡
- `muse-video-prompt`：六段式提示词和单段验证
- `muse-reference-studio`：项目锚点、多模态参考、生成与验收
- `muse-canvas-studio`：画布、项目包、生成和回推

需要先说清楚两件事。

第一，**MUSE2API 不是 muse.ai 官方 API**。它是网页自动化封装，适合个人技术研究和自己有权使用的账号。不要公开分享账号、Cookie 或管理 Key，也不要把本地管理页开到公网。

第二，这是一篇**搭建实录**。上游 MUSE2API 可以公开克隆，但本文里的 `/studio`、`tools/muse_*`、`canvas-data/seed-canvas.mjs` 和两个本地 Skill 是这次补的增强层，不在上游仓库里。前半段可以照做；后半段需要拿到同一套增强层，或者按接口自己实现等价桥接。

## 二、先把 MUSE2API 装起来

我使用的是 Windows 本地环境：

- Python 3.10+
- Node.js 22+
- Chrome
- FFmpeg / ffprobe
- Git

先检查：

```powershell
python --version
node --version
ffmpeg -version
```

然后克隆、建虚拟环境、装依赖：

```powershell
cd D:\
git clone https://github.com/czg86389-hub/muse2api.git QmMuseStudio
cd D:\QmMuseStudio

python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
Copy-Item .env.example .env
```

`.env` 先保持最小配置：

```dotenv
MUSE2API_KEY=m2a_your_local_key
MUSE2API_HOST=127.0.0.1
MUSE2API_PORT=18610
MUSE2API_CHROMIUM=C:\Program Files\Google\Chrome\Application\chrome.exe
MUSE2API_CONCURRENCY=2

MUSE2API_HOME=D:\QmMuseStudio
MUSE2API_PROFILE_ROOT=D:\QmMuseStudio\data\profiles
```

这三个目录变量容易混：

- `MUSE2API_HOME` 管 `.env`、账号库、任务和媒体数据的根目录。
- `MUSE2API_PROFILE_ROOT` 管 Chromium 的浏览器 profile，实际生成用 profile 在它下面的 `generate/`。
- `MUSE2API_HOME_DIR` 只影响 Chromium 的 `HOME` 兜底值和工作目录，默认是当前用户主目录，一般不用改。

启动：

```powershell
.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 18610
```

打开管理页：

```text
http://127.0.0.1:18610/admin
```

把 `MUSE2API_KEY` 粘进页面里的 API Key 输入框。

这里有一个小细节：**不要用 `?key=` 把 Key 拼在地址栏里**。地址栏会进入浏览器历史，也可能进入访问日志和截图。正确做法是打开 `/admin`，在页面内粘贴。

## 三、Key 和 Cookie 不是一回事

这是整个搭建里最容易混的一步。

`MUSE2API_KEY` 是本地接口的钥匙。它让 `/admin`、`/v1`、`/studio` 和 Codex 能调用你本机的 MUSE2API。

但 MUSE2API 要访问 muse.ai，还需要你的 **Muse 登录态 Cookie**。

所以完整过程是：

1. 在 `.env` 里设置 `MUSE2API_KEY`
2. 在 `/admin` 里保存这个 Key
3. 在浏览器里登录 muse.ai
4. 用项目自带的 Chrome 扩展把 Cookie 导入账号池
5. 在 `/admin` 点“测试”，确认会话有效

扩展安装路径是：

```text
扩展管理页 → 开发者模式 → 加载已解压的扩展程序 → 选择项目里的 extension 目录
```

导入时填：

```text
服务地址：http://127.0.0.1:18610
API Key：你的 MUSE2API_KEY
```

然后在 `/admin` 的账号池里点一次“测试”。这一步会打开 muse.ai 校验会话，不生成图片或视频。

最后检查模型列表：

```powershell
$key = ((Get-Content .env | Where-Object { $_ -match '^MUSE2API_KEY=' }) -split '=', 2)[1].Trim()
$headers = @{ Authorization = "Bearer $key" }
Invoke-RestMethod http://127.0.0.1:18610/v1/models -Headers $headers
```

正常会返回：

```text
muse-spark   对话
muse-image   生图 / 改图
muse-video   视频
```

这里的模型名是 MUSE2API 的逻辑路由名，不是 muse.ai 官方的模型 ID。

`/studio` 也用同一个 Key：

```text
http://127.0.0.1:18610/studio
```

点右上角的“Key 未设置”，把 Key 粘进去。它只保存在当前浏览器的 localStorage，不会写进 URL。

安全上至少做到：

- 只监听 `127.0.0.1`，不要把 18610 直接开到公网
- 不把 `.env`、Cookie、账号导出文件提交到 Git
- 不发布带 Key 的管理页截图
- 不把管理 Key 当“下游 Key”分发；拿到它等于拿到管理权

画布初始化脚本还会把 Key 明文写进 `canvas-data/private/channels/channels.json`，浏览器 profile 里则有 Cookie。发布前一定把 `canvas-data/private/`、`canvas-data/logs/`、`canvas-data/projects/`、`data/profiles/` 这些运行时目录加进 `.gitignore`，并检查 Git 历史里有没有泄露过。

## 四、把方法装进 Skill

接口能通，只代表“能调用”。要让它变成稳定的生产流程，还需要把方法写下来。

Codex 的项目级 Skill 放在：

```text
.agents/skills/
```

本次装了四个：

```text
muse-video-preproduction/   剧本、分镜、角色卡
muse-video-prompt/          六段式提示词、单段验证
muse-reference-studio/      锚点、多模态参考、生成、验收
muse-canvas-studio/         画布选材、项目包、回推
```

前两个来自开源仓库：

- `LuoJiangYong/muse-video-skill`
- `masonmosen/muse-video-prompt-skill`

后两个是本次项目新增的编排层，负责把本地端口、CLI 命令、参考顺序、画布约定和红线固定下来。

可以用 Codex 自带的 `skill-installer` 安装上游 Skill：

```powershell
$installer = "$env:USERPROFILE\.codex\skills\.system\skill-installer\scripts\install-skill-from-github.py"

python $installer `
  --repo LuoJiangYong/muse-video-skill `
  --path . `
  --ref main `
  --name muse-video-preproduction `
  --dest .agents\skills

python $installer `
  --repo masonmosen/muse-video-prompt-skill `
  --path . `
  --ref master `
  --name muse-video-prompt `
  --dest .agents\skills
```

`--name` 和 `--dest` 务必同时传：前者避免两个上游 Skill 都落成 `muse-video`，后者避免装到全局 `$CODEX_HOME\skills`。

也可以直接 `git clone` 后把目录复制进 `.agents/skills/`。判断标准很简单：目标目录里必须有 `SKILL.md`。

如果上游默认分支不是 `main` / `master`，按仓库实际分支改 `--ref`。

安装后新开一轮对话，先跑不消耗生成额度的命令：

```powershell
.venv\Scripts\python.exe tools\muse_studio.py doctor
.venv\Scripts\python.exe tools\muse_studio.py library --query "黑猫" --limit 1
```

Skill 本身不消耗额度。真正提交 `/v1/images` 或 `/v1/videos`，才会进入 Muse 的任务队列；生图也会消耗账号额度，批量生成前先确认提示词和参考素材。

## 五、接入无限画布

Infinite Canvas 的本地版启动很简单：

```powershell
npx -y @basketikun/infinite-canvas@latest serve `
  --data-dir D:\QmMuseStudio\canvas-data `
  --port 17371
```

浏览器打开：

```text
http://127.0.0.1:17371
```

启动后确认 17371 只监听本机；如果你的版本默认绑定 `0.0.0.0`，用工具的 host 参数或系统防火墙把它限制回 `127.0.0.1`。它是本机工具，没有登录保护。不要部署到公网，也不要把端口转发给不信任的人。

接下来把 MUSE2API 配成画布渠道。项目里有一个初始化脚本：

```text
canvas-data\seed-canvas.mjs
```

它会读取 `.env` 里的 `MUSE2API_KEY`，写入画布渠道和自定义调用脚本。运行前先确认脚本顶部的项目路径是你的实际路径：

```js
const root = "D:/QmMuseStudio";
```

然后执行：

```powershell
node D:\QmMuseStudio\canvas-data\seed-canvas.mjs
```

重启画布后，页面里会出现：

```text
渠道：Muse 本地
地址：http://127.0.0.1:18610
模型：muse-spark / muse-image / muse-video
```

这里有两个换机器时容易踩的坑：

1. `seed-canvas.mjs` 顶部的 `root` 是写死的，要改。
2. `canvas-data\start-canvas.bat` 里可能还写着旧机器的 `npx.cmd` 和项目路径；如果双击闪退，先改 bat，或者直接用上面的 `npx` 命令。

画布接入不是“填个 Base URL 就完了”。MUSE2API 和通用 OpenAI 渠道有三处差异，需要自定义脚本处理：

1. 生图比例要映射成 `aspect_ratio`
2. 有参考图时要走 `POST /v1/images/edits`，用 multipart 上传
3. 视频要创建任务后轮询 `GET /v1/videos/{id}`

这些逻辑在 `canvas-data/seed-canvas.mjs` 里已经写好。不要用通用渠道硬接，否则很容易出现比例不对、参考图没传上或结果 URL 读不到的问题。

画布和本地项目之间，再加一层桥接：

```text
tools/muse_canvas.py
```

它负责：

- `doctor`：检查画布和 MUSE2API
- `board`：读取画布实时节点
- `export`：把画布导出成项目包
- `import`：把项目包反向搭回画布
- `push`：把生成结果推回画布

画布页面必须停在具体项目里。`export` 默认允许回退到本地快照，要实时导出先跑 `board`，必要时加 `--no-fallback-offline`；`push` 必须依赖实时页面，页面关了会失败。

## 六、跑一遍完整流程

服务全部起来后，我建议按这个顺序走，不要一上来就批量生成。

这里最关键的一条是：**先让项目包存在，再用 `image --project` 登记锚点。** 因为 `image --project` 是先提交、下载，最后才登记；项目包不存在时，图可能生成了，却进不了 `project.json`。

### 1. 写策划

让 Codex 用 `muse-video-preproduction` 输出剧本、分镜、角色/场景/风格锚点清单和逐镜提示词草稿，放到：

```text
workbench-data/projects/my-film/plan/
```

可以先建目录：

```powershell
New-Item -ItemType Directory -Force .\workbench-data\projects\my-film\plan\anchors | Out-Null
```

### 2. 在画布搭镜头骨架，先导出项目包

一个分组就是一个镜头，标题以 `镜头`、`分镜`、`shot` 或 `scene` 开头：

```text
镜头01 开场
镜头02 产品特写
镜头03 使用场景
```

组里先放一个标题含“提示词”的文本节点，把六段式草稿写进去。组外暂时不放素材，锚点后面再回填。

画布页面保持打开，导出：

```powershell
.venv\Scripts\python.exe tools\muse_canvas.py export `
  --slug my-film `
  --duration 10 `
  --size 9:16 `
  --force `
  --json
```

得到：

```text
workbench-data/projects/my-film/
  project.json
  studio-project.json
  board.md
  refs/
  shots/shot-01.md
```

先用 `project show` 确认 `shots` 已有内容、`anchors` 可以为空。只有文本节点也能导出镜头骨架，不需要先有图片。

### 3. 用 `muse-image` 生成锚点并登记

项目包存在后，再跑：

```powershell
.venv\Scripts\python.exe tools\muse_studio.py image `
  --prompt-file .\workbench-data\projects\my-film\plan\anchors\anchor-01-character.txt `
  --size 16:9 `
  --name 角色三视图 `
  --role character `
  --project my-film `
  --json
```

角色三视图、定妆照、场景图、风格板、首帧、分镜图，统一走本地 `muse-image`。首帧/分镜图用 `--shot 1` 登记到具体镜头：

```powershell
.venv\Scripts\python.exe tools\muse_studio.py image `
  --prompt-file .\workbench-data\projects\my-film\plan\anchors\shot-01-first-frame.txt `
  --size 9:16 `
  --name 分镜01首帧 `
  --role other `
  --project my-film `
  --shot 1 `
  --json
```

不要把 Codex 自带的 `image_gen` 混进来。锚点和分镜图来源必须可追溯，`project.json > anchors[].source.tool` 必须是 `muse-image`；发现 `image_gen` 的锚点或分镜图要移除并隔离。

也不要用 `project add-ref --anchor` 冒充 AI 锚点：它写的是 `source.type=local`，没有 `source.tool=muse-image`，只适合你本来就拥有的本地素材。

### 4. 需要时把锚点回填画布

画布页面保持打开，并停在导出时的同一个项目：

```powershell
.venv\Scripts\python.exe tools\muse_canvas.py import `
  --project my-film `
  --anchors-only `
  --json
```

锚点会出现在画布根层，不进入镜头分组。只跑一次，重复运行会重复添加节点。如果提示项目不匹配，先切回导出时的画布，不要硬导到别的项目。

回填后不要再对同一个 slug 跑 `export --force`：导出会把画布节点重新物化成 `source.type=canvas`，`source.tool` 就不再是 `muse-image`。要改镜头结构，优先换新 slug；或者备份 `project.json` 后手工合并锚点数组，再逐条核对来源。

不需要在画布上看锚点，可以跳过这一步，项目包本身已经能驱动后续生成。

### 5. 写六段式提示词

```powershell
.venv\Scripts\python.exe tools\muse_studio.py project prompt my-film `
  --shot 1 `
  --prompt-file .\shot-01-prompt.txt
```

也可以直接改 `workbench-data/projects/my-film/shots/shot-01.md` 的 `MUSE-PROMPT` 区块。

六段式最低结构：

```text
[9:16 竖屏 / 10 秒 / 一句话场景]
主体：年龄、性别、外貌、服装、发型、配饰
动作/节拍：0-2 秒… 2-5 秒… 5-10 秒…
场景/光影：地点、时间、光源方向、色温、氛围
镜头：景别、机位、运镜、稳定/手持、禁止项
声音：环境音、拟音、对白、语气
参考说明：[图1] 锁角色，[图2] 锁场景，[视频1] 参考运镜
限制：不要换脸、不要变装、不要多指、不要字幕、不要水印
```

单镜不超过 10 秒，一镜只写 2–3 个动作节拍。画布里的文本节点是导出时的草稿；导出后以 `shots/*.md` 和 `project.json` 为准。

### 6. 检查来源

```powershell
$manifest = .venv\Scripts\python.exe tools\muse_studio.py project show my-film --json | ConvertFrom-Json
$manifest.anchors | Format-Table name, role, @{n='tool';e={$_.source.tool}}
```

所有锚点的 `source.tool` 都应该是 `muse-image`。如果出现 `image_gen` 或来源不明的素材，停下来处理，不要继续提交。

### 7. 先 dry-run

```powershell
$check = .venv\Scripts\python.exe tools\muse_studio.py project video my-film `
  --shot 1 `
  --dry-run `
  --json | ConvertFrom-Json

$check.dry_run
$check.references.Count
```

确认提示词非空、参考数量不超过 10 个、单文件不超过约 40 MiB、总大小不超过约 100 MiB、时长和画幅正确。

注意：带 `--json` 时，输出里是 `"dry_run": true`，不会打印“未提交”四个字；去掉 `--json`，终端才会显示“校验通过（未提交）”。

### 8. 确认后再生成

真实提交会消耗 Muse 额度。没有明确确认，不要提交。

```powershell
.venv\Scripts\python.exe tools\muse_studio.py project video my-film `
  --shot 1 `
  --wait `
  --out .\workbench-data\projects\my-film\output `
  --json
```

如果超时，只按 task id 查询：

```powershell
.venv\Scripts\python.exe tools\muse_studio.py task <task-id> --wait --download
```

不要因为超时重新提交。

### 9. 验收并回推

先用 `ffprobe` 看时长、尺寸、编码，再抽帧检查人物、服装、场景、手部、文字和水印。

画布页面保持打开；`push` 依赖实时页面，页面关闭会失败。

```powershell
.venv\Scripts\python.exe tools\muse_canvas.py push `
  --project my-film `
  --shot 1 `
  --file .\workbench-data\projects\my-film\output\<clip>.mp4 `
  --title "镜头01 结果 v1" `
  --json
```

结果节点会出现在画布右侧，需要时再拖进对应镜头组。

## 七、这套流程最重要的几个边界

第一，**不承诺锁脸**。参考图可能不像，跨段可能换脸。重要项目要靠更短镜头、更明确的锚点、关键词逐字复用和人工筛选降低风险。

第二，**单段不要超过 10 秒**。长片不是一条超长提示词，而是多个可独立验收的短段。

第三，**任务完成不等于画面正确**。必须抽帧、看片、人工终验。音频、口型、动作连贯性尤其不能靠接口状态判断。

第四，**超时只查 task id，不重复提交**。真实视频任务会消耗额度，重复提交是最容易犯的错误。

第五，**不要把本地服务直接暴露出去**。画布本地版没有登录保护；MUSE2API 默认也只适合本机，若要公网访问，必须按上游 README 做反向代理、独立前置 Key，并让管理页走 SSH 隧道。

第六，**不要把网页自动化说成官方 API**。MUSE2API 是开源的非官方接入，muse.ai 的页面结构变化可能影响选择器，使用前要确认自己有权操作账号，并遵守服务条款。

## 八、这套东西适合谁

适合：

- 想用 Codex 编排 Muse 短视频、广告、产品演示的人
- 需要把剧本、分镜、角色锚点、参考素材和生成结果放在一条链路上的人
- 能接受本地部署、愿意自己看日志和排错的人

不适合：

- 想要开箱即用 SaaS 的人
- 想把账号和额度公开分享给别人的人
- 期待“一次生成就锁脸、跨段完全一致”的人

对我来说，这次搭建最大的价值不是多了一个生成按钮，而是把“选材、写提示词、生成、验收、回推”变成了一条 Codex 能理解、能重复执行的流程。

工具会更新，页面会变化，但这条分工不会变：

**MUSE2API 负责接口，Skill 负责方法，无限画布负责视觉决策，Codex 负责编排。**
