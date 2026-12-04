# 把 Muse 网页能力接进 Codex：MUSE2API + Skill + 无限画布搭建实录

> 这是 v1 搭建实录。使用 GitHub 完整包和 Harness 安装，请从 [QmMuseStudio 从零搭建教程 v3](QmMuseStudio-从零搭建教程-v3.md) 开始。

> 这次搭建的目标不是“做一个聊天机器人”，而是把 Muse 的网页能力变成一条 Codex 可以调用的生产链：在画布上选素材，在工作台里写提示词，在本地提交生成，验收后再把结果推回画布。
>
> 本文按实际搭建顺序写成：先装 MUSE2API，再配 Key 和 Muse 登录态，接着装 Skills，最后接入无限画布并跑通一条完整流程。
>
> **复刻边界（先读）**
>
> 这是一篇基于本机已落地项目的“搭建实录”，不是“克隆一个仓库就能全自动复现”的安装包说明。
>
> 上游可以公开获取的是 MUSE2API、Infinite Canvas 和两个上游 Skill。本文里的 `/studio`、`tools/muse_studio.py`、`tools/muse_canvas.py`、`canvas-data/seed-canvas.mjs` 以及 `muse-reference-studio`、`muse-canvas-studio` 两个 Skill，是这次在项目目录里补的增强层，不属于上游 MUSE2API。
>
> 所以：第 1–2 节和 3.2 节可以按上游直接复刻；第 3.3 节与第 4–5 节是增强层的设计、命令和运行约定。读者需要拿到同一套增强层，或按接口自己实现等价桥接。本文不会把“只克隆上游”说成能跑通全链路；如果后续公开增强层，把这一段替换成仓库地址和版本号即可。

## 0. 先看全貌：这套系统由什么组成

这次用的不是一个“大而全”的软件，而是四个角色拼起来的本地工作流：

```text
muse.ai 网页（你自己的账号登录态）
        │ Cookie
        ▼
MUSE2API（http://127.0.0.1:18610）
  ├─ /admin      账号池、会话、任务、媒体库
  ├─ /v1         OpenAI 兼容 API
  └─ /studio     全能参考工作台
        ▲
        │ CLI / HTTP
        ├────────────── Codex
        │
Infinite Canvas（http://127.0.0.1:17371）
        ▲
        └─ tools/muse_canvas.py：画布 ↔ 项目包 ↔ 生成结果
```

四个角色不要混：

| 角色 | 入口 | 负责 | 不负责 |
|---|---|---|---|
| Codex | 当前对话 + CLI | 编排顺序、调用工具、轮询、抽帧、回推 | 替你做最终审美判断 |
| 无限画布 | `http://127.0.0.1:17371` | 视觉选材、镜头分组、结果回看 | 可靠保存最终提示词和任务队列 |
| `/studio` | `http://127.0.0.1:18610/studio` | 单镜精修、锚点、参考顺序、手动生成 | 自由画布式选材 |
| MUSE2API | `http://127.0.0.1:18610` | 账号池、模型通道、任务和媒体库 | 写剧本、做分镜 |

### 0.1 用到的开源项目

| 层 | 项目 | 作用 | 许可证 |
|---|---|---|---|
| Muse 网关 | [czg86389-hub/muse2api](https://github.com/czg86389-hub/muse2api) | 把 muse.ai 网页能力封装成本地 OpenAI 兼容接口 | MIT |
| 无限画布 | [basketikun/infinite-canvas](https://github.com/basketikun/infinite-canvas) | 本地无限画布、素材编排、模型渠道 | MIT |
| 前期 Skill | [LuoJiangYong/muse-video-skill](https://github.com/LuoJiangYong/muse-video-skill) | 剧本、分镜、角色卡、Creative Package | MIT |
| 提示词 Skill | [masonmosen/muse-video-prompt-skill](https://github.com/masonmosen/muse-video-prompt-skill) | 六段式提示词、单段验证、长片接续 | MIT |
| 本地工作台与桥接 | 本次项目自建（不在上游） | `/studio`、`muse_studio.py`、`muse_canvas.py`、两个本地 Skill | 随本次项目，未随上游发布 |
| 提示词库 | [apimodels/muse-video-prompts](https://github.com/apimodels/muse-video-prompts) | 205 条 Muse 视频提示词 | CC BY 4.0 |

这里要特别说明：**MUSE2API 不是 muse.ai 官方 API**。它通过 Chromium/CDP 驱动网页端能力，再包装成本地接口。它适合个人技术研究和自己有权使用的账号，不适合把账号、Cookie 或管理页直接开放给别人。

另外，`QmMuseStudio` 是本次本地增强层的名字；底座仍然是上游 MUSE2API，画布仍然是上游 Infinite Canvas。只克隆上游 MUSE2API，不会有本文里的 `/studio`、画布桥接和两个本地 Skill；两个上游 Skill 可以单独安装。

本文所说的“增强层”至少包括这些文件或目录；缺少其中任何一项，第 4–5 节就不能原样照抄：

```text
studio.html / studio.css / studio.js       /studio 页面
tools/muse_studio.py                       项目包、锚点、生成与验收 CLI
tools/muse_canvas.py                       画布导出、导入、回推桥接
tools/muse_project.py                      项目包数据模型
canvas-data/seed-canvas.mjs                画布渠道和自定义脚本初始化
.agents/skills/muse-reference-studio/      本地编排 Skill
.agents/skills/muse-canvas-studio/         本地画布 Skill
```

### 0.2 本次落地环境

- Windows 10/11
- Python 3.12.10
- Node.js 24.20.0（Infinite Canvas 要求 Node.js 22+）
- Chrome：`C:\Program Files\Google\Chrome\Application\chrome.exe`
- FFmpeg / ffprobe 9.0.1
- MUSE2API 1.6.14
- `@basketikun/infinite-canvas` 1.0.0

> 说明：以下是本次落地环境的版本记录。本轮补写教程只做了代码与文档核对，没有重新启动本地端口，也没有提交任何生图或生视频任务。

如果你的版本更新，命令可能有细微变化；关键路径和配置项是一样的。

---

## 1. 第一步：安装 MUSE2API

### 1.1 准备系统依赖

Windows 本地需要：

1. Python 3.10+
2. Chrome 或 Chromium
3. Git
4. FFmpeg / ffprobe（视频缩略图、时长检查、拼接会用到）
5. Node.js 22+（第 4 节接无限画布时用）

先确认命令可用：

```powershell
python --version
node --version
ffmpeg -version
ffprobe -version
```

如果 `ffmpeg` 不在 PATH 里，可以先把完整路径加入环境变量，或者在命令里写绝对路径。

### 1.2 克隆并安装

```powershell
cd D:\
git clone https://github.com/czg86389-hub/muse2api.git QmMuseStudio
cd D:\QmMuseStudio

python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
Copy-Item .env.example .env
```

如果你的项目目录不在 `D:\QmMuseStudio`，后面所有命令都要同步替换路径。如果你拿到的是本次已经增强过的项目目录，可以直接进入下一节；如果只是从上游重新克隆，此时只有 MUSE2API 底座，第 4 节开始需要把增强层放回同一目录。

### 1.3 配置 `.env`

本地单机建议从最小配置开始：

```dotenv
MUSE2API_KEY=m2a_your_local_key
MUSE2API_HOST=127.0.0.1
MUSE2API_PORT=18610

MUSE2API_CHROMIUM=C:\Program Files\Google\Chrome\Application\chrome.exe
MUSE2API_CDP_PORT=19210

MUSE2API_CONCURRENCY=2

MUSE2API_IMAGE_TIMEOUT=240
MUSE2API_VIDEO_TIMEOUT=600
MUSE2API_CHAT_TIMEOUT=300

MUSE2API_HOME=D:\QmMuseStudio
MUSE2API_PROFILE_ROOT=D:\QmMuseStudio\data\profiles
```

这三个目录变量别混：

| 变量 | 控制什么 | 默认值 / 建议 |
|---|---|---|
| `MUSE2API_HOME` | `.env`、`data/` 账号库、任务记录、媒体和下载目录的根 | 默认就是项目目录；想集中到别处再改 |
| `MUSE2API_PROFILE_ROOT` | Chromium 用户数据目录的根，实际生成用 profile 是它下面的 `generate/` | 默认 `%USERPROFILE%\muse2api-profiles`；建议放到项目 `data\profiles` 并加入 `.gitignore` |
| `MUSE2API_HOME_DIR` | 给 Chromium 的 `HOME` 兜底值和工作目录 | 默认当前用户主目录；一般不用改，只有需要改变浏览器 HOME 时才设置 |

`MUSE2API_KEY` 建议显式设置为 `m2a_` 开头的随机字符串。留空时程序会在首次启动时生成并写回 `.env`，但显式配置更方便备份和迁移。

不要把 `MUSE2API_KEY` 和 Muse 账号密码混为一谈：前者只是本地 API 的鉴权密钥，后者才是上游登录凭据。

`MUSE2API_CONCURRENCY` 不要机械调大：一个账号同一时间只能跑一个任务，账号少时调大只会增加内存占用；按账号数量和机器内存设置。

### 1.4 启动服务

在项目根目录运行：

```powershell
.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 18610
```

另开一个终端检查：

```powershell
Invoke-RestMethod http://127.0.0.1:18610/healthz
Invoke-RestMethod http://127.0.0.1:18610/readyz
```

管理页地址：

```text
http://127.0.0.1:18610/admin
```

第一次进入时，把 `MUSE2API_KEY` 粘贴到页面里的 API Key 输入框。**不要用 `?key=` 把密钥拼在 URL 上**，那会进入浏览器历史、访问日志和截图。

### 1.5 启动失败先看日志

用根目录的 `start.ps1` 启动时，日志会写到：

```text
canvas-data\logs\muse2api.out.log
canvas-data\logs\muse2api.err.log
```

常见原因：

- Python 虚拟环境不存在
- Chromium / Chrome 路径不对
- 18610 被其他进程占用
- 依赖没有装进 `.venv`
- 服务启动后立刻退出

检查端口：

```powershell
Get-NetTCPConnection -LocalPort 18610 -ErrorAction SilentlyContinue
```

---

## 2. 第二步：配置 Key，连通网页 Muse 能力

### 2.1 先分清三把“钥匙”

| 名称 | 存在哪里 | 用途 |
|---|---|---|
| `MUSE2API_KEY` | 项目 `.env`、`/admin`、`/studio` 的 localStorage | 让本地客户端调用 MUSE2API |
| Muse 登录 Cookie | 通过浏览器扩展导入到 MUSE2API 账号池 | 让 MUSE2API 能以你的账号访问 muse.ai |
| 客户端 API Key | 下游工具里填的 Key | 本质上还是 `MUSE2API_KEY` |

最容易误解的是：**Key 不是 Muse 登录凭证**。真正连通网页 Muse 的，是你在浏览器里登录 muse.ai 后导入的 Cookie。

### 2.2 在 MUSE2API 里保存本地 Key

1. 打开 `http://127.0.0.1:18610/admin`
2. 在 API Key 输入框粘贴 `.env` 里的 `MUSE2API_KEY`
3. 保存
4. 刷新页面，确认账号池和任务面板能正常读取

### 2.3 导入 Muse 账号登录态

项目自带 Chrome / Edge 扩展，目录是 `extension/`。

1. 打开 `chrome://extensions` 或 `edge://extensions`
2. 打开右上角“开发者模式”
3. 选择“加载已解压的扩展程序”
4. 选中项目里的 `extension` 目录
5. 在同一浏览器里登录 `https://muse.ai/`，进入聊天主界面
6. 点击扩展图标
7. 服务地址填 `http://127.0.0.1:18610`
8. API Key 填 `MUSE2API_KEY`
9. 点击“读取并导入”

然后在 `/admin` 的账号池里点一次“测试”。这一步会真实打开 muse.ai 校验会话，不生成图片或视频。

如果不想装扩展，也可以使用项目里的 Tampermonkey 脚本：

```text
tools/muse2api_cookie_importer.user.js
```

### 2.4 验证 API 通道

模型列表需要鉴权：

```powershell
$key = ((Get-Content .env | Where-Object { $_ -match '^MUSE2API_KEY=' }) -split '=', 2)[1].Trim()
$headers = @{ Authorization = "Bearer $key" }
Invoke-RestMethod http://127.0.0.1:18610/v1/models -Headers $headers
```

正常会看到三个逻辑模型：

- `muse-spark`：对话
- `muse-image`：生图 / 改图
- `muse-video`：视频

`/readyz` 里重点看启用账号数和浏览器状态；`/v1/models` 正常，只代表本地接口和模型路由正常，不代表每个账号都能立刻生成。

### 2.5 让 `/studio` 连上同一个 Key

打开：

```text
http://127.0.0.1:18610/studio
```

点击右上角的“Key 未设置”或 `⌘` 按钮，把同一个 `MUSE2API_KEY` 粘进去。Key 只保存在当前浏览器的 localStorage 里，不会写进 URL。

如果出现 401：

- 检查 `.env` 是否改过 Key 但服务没重启
- 检查 `/admin` 和 `/studio` 填的是不是同一个 Key
- 检查是否把 Key 拼到了 URL 里
- 清掉浏览器站点数据后重新填一次

### 2.6 这一层的安全底线

- 只监听 `127.0.0.1`，不要直接把 18610 开到公网
- 若确需远程调用，按上游 README 只暴露 `/v1/*`、反代校验独立前置 Key、管理页走 SSH 隧道；不要把带管理权限的 18610 直接暴露
- 不要把 `.env`、Cookie、账号导出文件提交到 Git
- 不要把带 Key 的管理页截图发出去
- 不要把管理 Key 当作“下游 Key”随便分发；拿到它等于拿到管理权
- 账号 Cookie 会过期，失效后重新登录并导入，不要反复用旧 Cookie 撞接口

### 2.7 发布或提交前，先把运行时密钥挡在 Git 外

画布初始化脚本会把 `MUSE2API_KEY` 明文写进：

```text
canvas-data\private\channels\channels.json
```

浏览器 profile 里则有 muse.ai 的 Cookie。它们都不应该进 Git。请在你的 `.gitignore` 里至少加入：

```gitignore
canvas-data/private/
canvas-data/logs/
canvas-data/projects/
canvas-data/records/
canvas-data/assets/
canvas-data/library/
canvas-data/workspace.json
canvas-data/.canvas.*
canvas-data/scripts/state.json
data/profiles/
```

注意：`.gitignore` 只对“还没被 Git 跟踪”的文件生效。如果这些文件已经被提交过，要先用 `git rm --cached` 从索引移除，再检查历史里有没有密钥；只加忽略规则不等于删掉历史。

提交前至少跑一次：

```powershell
git status --short
git ls-files | Select-String -Pattern 'channels.json|accounts.json|\.env$|profiles/'
```

如果输出里出现 `channels.json`、`accounts.json`、`.env` 或浏览器 profile，先停下来处理，不要继续提交或发布。

---

## 3. 第三步：安装项目级 Skills

### 3.1 为什么用项目级 `.agents/skills`

Codex 支持项目级 Skill。把 Skill 放在项目根目录的 `.agents/skills/` 里，只有这个项目生效，不会污染全局环境，也方便随项目一起备份和迁移。

本次装了四个：

| 目录 | 来源 | 职责 |
|---|---|---|
| `muse-video-preproduction` | 上游 `LuoJiangYong/muse-video-skill` | 创意、剧本、分镜、角色卡、Creative Package |
| `muse-video-prompt` | 上游 `masonmosen/muse-video-prompt-skill` | 六段式提示词、单段验证、长片接续 |
| `muse-reference-studio` | 本次新增 | 项目锚点、多模态参考、生成、轮询、验收的总编排 |
| `muse-canvas-studio` | 本次新增 | 无限画布选材、导出项目包、生成、回推 |

两个上游 Skill 都改名过，目的是避免路由冲突：上游可能都叫 `muse-video`，本地一个叫 `muse-video-preproduction`，一个叫 `muse-video-prompt`。

### 3.2 用 skill-installer 安装上游 Skill

Codex 默认自带 `skill-installer`。在 PowerShell 里可以这样装：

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

`--name` 和 `--dest` 不要省：不传 `--dest` 时默认装到 `$CODEX_HOME\skills`；两个上游 Skill 都可能落到 `muse-video`，不传 `--name` 会装错位置或互相覆盖。

如果你的 `CODEX_HOME` 不是默认位置，把第一行改成实际的 `skills\.system\skill-installer\scripts\install-skill-from-github.py` 路径。

如果上游默认分支不是 `main` / `master`，按仓库实际分支改 `--ref`；不确定时先打开仓库看默认分支。

也可以直接让 Codex 执行：

> 用 skill-installer 从 `LuoJiangYong/muse-video-skill` 安装到本项目的 `.agents/skills/muse-video-preproduction`，从 `masonmosen/muse-video-prompt-skill` 安装到 `.agents/skills/muse-video-prompt`。

如果下载模式失败，再退回 `git clone` 后复制目录。判断标准只有一个：目标目录里必须有 `SKILL.md`。

### 3.3 放入本次新增的两个 Skill

`muse-reference-studio` 和 `muse-canvas-studio` 是本次项目新增的编排层，不在上述两个上游仓库里。完整复刻时，把项目里的 `.agents/skills/` 目录一起保留：

```text
.agents/skills/
  muse-video-preproduction/
  muse-video-prompt/
  muse-reference-studio/
  muse-canvas-studio/
```

这两个 Skill 的价值不是“再写一套方法论文档”，而是把本地路径、端口、CLI 命令、参考顺序、画布约定和红线固定下来，让 Codex 每次都知道该走哪条链路。

### 3.4 验证 Skill 是否被识别

1. 确认每个目录都有 `SKILL.md`
2. 确认 frontmatter 里的 `name` 和目录名一致
3. 新开一轮 Codex 对话
4. 先用不消耗生成额度的命令验证：

```powershell
.venv\Scripts\python.exe tools\muse_studio.py doctor
.venv\Scripts\python.exe tools\muse_studio.py library --query "黑猫" --limit 1
```

Skill 本身不消耗额度。真正调用 `/v1/images` 或 `/v1/videos` 才会进入 Muse 的任务队列；生图也会消耗账号额度，批量生成前先确认提示词和参考素材。

---

## 4. 第四步：接入无限画布

### 4.1 Infinite Canvas 是什么

[Infinite Canvas](https://github.com/basketikun/infinite-canvas) 是一个开源无限画布工作台，支持多画布项目、节点拖拽、连线、图片生成、参考图、模型渠道和 MCP。它适合在本机做视觉选材和镜头分组。

本次用的是它的 CLI 本地版，不是纯 Web 版，也不是桌面版。

要求：

- Node.js 22+
- 本机端口 `17371`
- 数据目录独立保存

### 4.2 启动画布

在项目根目录直接运行：

```powershell
npx -y @basketikun/infinite-canvas@latest serve `
  --data-dir D:\QmMuseStudio\canvas-data `
  --port 17371
```

浏览器打开：

```text
http://127.0.0.1:17371
```

启动后确认 17371 只监听本机；如果你的版本默认绑定 `0.0.0.0`，用工具的 host 参数或系统防火墙把它限制回 `127.0.0.1`。本地版没有登录保护，**只适合本机个人使用**。不要把它部署到公网，也不要把端口转发给不信任的人。

### 4.3 把 MUSE2API 配成画布渠道

本次画布的数据目录是 `canvas-data/`。里面有一个初始化脚本：

```text
canvas-data\seed-canvas.mjs
```

它会读取项目根目录 `.env` 里的 `MUSE2API_KEY`，然后写入：

- `canvas-data\private\channels\channels.json`
- `canvas-data\scripts\state.json`

如果你的项目不在 `D:\QmMuseStudio`，先改脚本顶部的：

```js
const root = "D:/QmMuseStudio";
```

另外，`canvas-data\start-canvas.bat` 是本次机器上的快捷启动器，里面写死了 `D:\devEnv\nodejs\npx.cmd` 和 `D:\QmMuseStudio`。换机器时，要么把这两个路径改成你的实际路径，要么直接用 4.2 节的 `npx` 命令；不要双击一个还指向旧机器的 bat 然后怀疑服务坏了。

然后运行：

```powershell
node D:\QmMuseStudio\canvas-data\seed-canvas.mjs
```

脚本不会生成图片或视频，只写渠道和调用脚本。写完后重启画布服务，让页面重新读取配置。

**安全提醒**：渠道文件里的 API Key 是明文。请按第 2.7 节把 `canvas-data/private/` 加进 `.gitignore`，不要把 `channels.json` 发给别人或贴到截图里。

画布里会出现一个渠道：

```text
名称：Muse 本地
地址：http://127.0.0.1:18610
分组：默认分组
模型：muse-spark / muse-image / muse-video
```

### 4.4 画布与 MUSE2API 的适配点

画布的通用 OpenAI 渠道和 MUSE2API 不完全一样，所以本次加了两个自定义脚本：

- `Muse 生图 / 改图`
  - 文生图走 `POST /v1/images/generations`
  - 有参考图时走 `POST /v1/images/edits`
  - 把画布的 `options.ratio` 映射成 `aspect_ratio`
  - 把 `/v1/media/...` 相对地址补成绝对地址
- `Muse 视频`
  - `POST /v1/videos` 创建任务
  - 拿到 task id 后轮询 `GET /v1/videos/{id}`
  - 参考图先转 data URL，避免本地回环地址被拒绝

这一步很关键：如果直接拿“通用 OpenAI 图片渠道”硬接，画布可能能请求成功，但比例、参考图上传或结果 URL 会出问题。

### 4.5 本地桥接脚本

项目里的 `tools/muse_canvas.py` 负责画布与 MUSE2API 之间的项目包转换：

```text
画布分组 / 素材
      │ export
      ▼
workbench-data/projects/<slug>/
  project.json
  studio-project.json
  board.md
  refs/
  shots/shot-01.md
      │
      ├─ CLI 生成
      └─ 导入 /studio
      │
      ▼ push
画布结果节点
```

常用命令：

```powershell
.venv\Scripts\python.exe tools\muse_canvas.py doctor --json
.venv\Scripts\python.exe tools\muse_canvas.py board --json

.venv\Scripts\python.exe tools\muse_canvas.py export `
  --slug my-film `
  --duration 10 `
  --size 9:16 `
  --force `
  --json
```

约束：

- 画布页面必须保持打开
- 画布必须停在具体项目，URL 形如 `/canvas/<id>`
- 不要直接改 `canvas-data` 里的底层数据
- `export` 默认允许回退到本地快照；要实时导出，先跑 `board`，并加 `--no-fallback-offline`
- `push` 必须依赖实时页面，页面关闭或 WebSocket 断开时会失败

### 4.6 一条命令启动两个服务

本次项目加了一个根目录启动脚本：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1
```

或者双击：

```text
start.bat
```

它会：

1. 检查 18610 是否已监听，没有就启动 MUSE2API
2. 检查 17371 是否已监听，没有就启动画布
3. 等待 HTTP 就绪
4. 打印服务状态和日志目录

画布启动器在：

```text
canvas-data\start-canvas.bat
```

日志在：

```text
canvas-data\logs\
```

`start.ps1` 用 `$PSScriptRoot` 定位项目，整体是可移植的；但 `canvas-data\start-canvas.bat` 仍有硬编码路径。换机器时先按 4.3 节检查 `seed-canvas.mjs` 和 `start-canvas.bat` 两处，再运行一键启动。如果你只克隆了上游，没有这些脚本，就分别手动启动 MUSE2API 和 Infinite Canvas。

---

## 5. 一次完整生产流程

服务都起来之后，不要急着批量生成。先按下面顺序走一遍。

这一节有一个关键顺序：**先让项目包存在，再用 `muse_studio.py image --project` 登记锚点。** 因为 `image --project` 是先提交、下载，最后才登记；如果项目包不存在，图片可能已经生成，却登记不进 `project.json`。

### 5.1 写 Creative Package

先让 Codex 用 `muse-video-preproduction` 做前期：

> 用 `muse-video-preproduction` 给我做一条 30 秒竖屏短片。主题是……，受众是……。
> 输出到 `workbench-data/projects/<slug>/plan/`，包含剧本、分镜表、角色/场景/风格锚点清单、每镜六段式提示词草稿。

可以先建目录，避免后面导出项目包时找不到计划文件：

```powershell
New-Item -ItemType Directory -Force .\workbench-data\projects\my-film\plan\anchors | Out-Null
```

拆镜纪律：

- 单段 5 / 6 / 8 / 10 秒，不超过 10 秒
- 一镜只写 2–3 个动作节拍
- 台词短句化
- 人物外貌、服装、发型关键词逐字复用

### 5.2 先在画布搭镜头骨架，再导出项目包

这一步只搭结构，不生成图片：

1. 在 Infinite Canvas 新建项目 `my-film`
2. 一个分组 = 一个镜头，标题必须以 `镜头`、`分镜`、`shot` 或 `scene` 开头：

```text
镜头01 开场
镜头02 产品特写
镜头03 使用场景
```

3. 每个分组里放一个标题含“提示词”“Prompt”“分镜”或“脚本”的文本节点，先把六段式草稿写进去
4. 组外暂时不要放素材；后面生成的锚点会统一回填

画布页面保持打开，然后导出：

```powershell
.venv\Scripts\python.exe tools\muse_canvas.py doctor --json
.venv\Scripts\python.exe tools\muse_canvas.py board --json

.venv\Scripts\python.exe tools\muse_canvas.py export `
  --slug my-film `
  --duration 10 `
  --size 9:16 `
  --force `
  --json
```

检查项目包：

```powershell
.venv\Scripts\python.exe tools\muse_studio.py project show my-film --json
```

重点确认：

- 镜头数量和顺序正确
- 每镜的 `prompt_file` 存在
- 此时 `anchors` 可以为空，`shots` 已经存在

只要画布里有可识别的镜头分组，即使暂时没有图片节点，也能导出项目骨架。导出前先跑 `board`；`export` 默认可能回退到本地快照，要强制实时导出就加 `--no-fallback-offline`。

### 5.3 用 `muse-image` 生成锚点，并登记到项目

现在项目包已经存在，可以安全地加 `--project`。角色三视图、定妆照、场景图、风格板、首帧、分镜图，本次全部走本地 MUSE2API 的 `muse-image`：

```powershell
.venv\Scripts\python.exe tools\muse_studio.py image `
  --prompt-file .\workbench-data\projects\my-film\plan\anchors\anchor-01-character.txt `
  --size 16:9 `
  --name 角色三视图 `
  --role character `
  --project my-film `
  --json
```

场景、风格同理，只改 `--prompt-file`、`--name` 和 `--role`。竖屏项目把 `--size` 换成 `9:16`。

批量生成前可以给同一条命令加 `--dry-run`，先校验提示词文件、参考图和参数；它只做本地检查，不提交生图任务。

首帧、分镜图这类镜头级素材，用 `--shot` 登记到具体镜头：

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

为什么必须这样登记：

1. 锚点来源必须可追溯
2. `project.json > anchors[].source.tool` 必须是 `muse-image`
3. 如果发现 `image_gen` 生成的锚点或分镜图，应从项目参考中移除并隔离，不能带进视频生成

不要用 Codex 自带的 `image_gen` 替代。也不要用 `project add-ref --anchor` 冒充 AI 锚点：那个命令写的是 `source.type=local`，没有 `source.tool=muse-image`。`add-ref` 只适合你本来就拥有的本地素材。

### 5.4 把锚点回填画布，但不要重新导出项目包

生成完锚点后，可以把它们放回画布做视觉检查。画布页面保持打开，并停在导出时的同一个项目：

```powershell
.venv\Scripts\python.exe tools\muse_canvas.py import `
  --project my-film `
  --anchors-only `
  --json
```

锚点节点会出现在画布根层，不会加入现有镜头分组；这正是“项目锚点”的语义。只跑一次，重复运行会重复添加锚点节点。如果提示项目不匹配，先切回导出时的画布，不要用 `--allow-other-project` 硬导到别的项目。

**来源保护**：这一步之后，`project.json` 是锚点来源的权威记录。不要再对同一个 slug 跑 `export --force`。`export` 会把画布节点重新物化成 `source.type=canvas`，`source.tool` 就不再是 `muse-image`。如果确实要调整镜头结构，优先换一个新 slug；或者先备份 `project.json`，导出后把原 `anchors` 数组合并回去，再逐条核对 `source.tool`。

如果你不需要在画布上看锚点，也可以跳过这一步；项目包本身已经能驱动后续生成。

### 5.5 写最终提示词

可以直接改：

```text
workbench-data/projects/my-film/shots/shot-01.md
```

只改 `MUSE-PROMPT:START` 和 `MUSE-PROMPT:END` 之间。也可以用 CLI：

```powershell
.venv\Scripts\python.exe tools\muse_studio.py project prompt my-film `
  --shot 1 `
  --prompt-file .\shot-01-prompt.txt
```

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

画布里的文本节点是第一次导出时的草稿；导出后以 `shots/*.md` 和 `project.json` 为准。如果希望画布也显示最终稿，请在第一次导出前就把六段式写进文本节点，或者手工同步文本节点，但不要为了同步再强制导出同一个 slug。

### 5.6 检查项目包和素材来源

```powershell
$manifest = .venv\Scripts\python.exe tools\muse_studio.py project show my-film --json | ConvertFrom-Json

$manifest.anchors | Format-Table name, role, @{n='tool';e={$_.source.tool}}
$manifest.shots | Format-Table id, title, @{n='refs';e={$_.refs.Count}}
```

发布或生成前，至少确认：

- 镜头数量和顺序
- 每镜参考顺序
- `final_prompt` 是否为空
- `[图N]` / `[视频N]` / `[音频N]` / `[文档N]` 和实际素材是否对得上
- 时长和画幅是否正确
- 所有锚点的 `source.tool` 都是 `muse-image`

可以用 PowerShell 做一次硬检查：

```powershell
$badAnchors = @($manifest.anchors | Where-Object { $_.source.tool -ne 'muse-image' })
$badRefs = @($manifest.shots | ForEach-Object { $_.refs } | Where-Object { $_.source.tool -eq 'image_gen' })

if ($badAnchors.Count -or $badRefs.Count) {
  Write-Host '发现不合规素材，停止提交：' -ForegroundColor Red
  $badAnchors | Format-Table name, file, @{n='tool';e={$_.source.tool}}
  $badRefs | Format-Table name, file
  throw '请移除 image_gen 或来源不明的素材，并用 muse-image 重新生成。'
}
```

### 5.7 先 dry-run

```powershell
$check = .venv\Scripts\python.exe tools\muse_studio.py project video my-film `
  --shot 1 `
  --dry-run `
  --json | ConvertFrom-Json

$check.dry_run
$check.prompt_chars
$check.references.Count
$check.duration
$check.size
```

确认：

- `dry_run` 是 `true`
- 提示词非空
- 参考数量 ≤ 10
- 单文件 ≤ 约 40 MiB，总量 ≤ 约 100 MiB
- 时长是 5 / 6 / 8 / 10 秒

注意：带 `--json` 时，程序输出的是 `"dry_run": true`，不会打印“未提交”这四个字；去掉 `--json`，终端才会显示“校验通过（未提交）”。

### 5.8 用户确认后再真实提交

真实提交会消耗 Muse 额度。没有明确确认，不要提交。

```powershell
.venv\Scripts\python.exe tools\muse_studio.py project video my-film `
  --shot 1 `
  --wait `
  --out .\workbench-data\projects\my-film\output `
  --json
```

提交后保存 `task_id`。如果命令超时或进程退出，只按 task id 查询：

```powershell
.venv\Scripts\python.exe tools\muse_studio.py task <task-id> --wait --download
```

不要因为超时重新提交。

### 5.9 验收

```powershell
ffprobe -v error `
  -show_entries format=duration,size:stream=codec_name,width,height `
  -of json .\workbench-data\projects\my-film\output\<clip>.mp4
```

抽帧：

```powershell
.venv\Scripts\python.exe .agents\skills\muse-video-prompt\bin\extract_frames.py `
  .\workbench-data\projects\my-film\output\<clip>.mp4 3
```

检查人物、服装、场景、手部、文字、水印、闪帧、跳切。音频、口型、动作连贯性要让用户终验。

### 5.10 回推画布

画布页面保持打开；`push` 依赖实时页面，页面关闭或 WebSocket 断开时会失败。

```powershell
.venv\Scripts\python.exe tools\muse_canvas.py push `
  --project my-film `
  --shot 1 `
  --file .\workbench-data\projects\my-film\output\<clip>.mp4 `
  --title "镜头01 结果 v1" `
  --json
```

结果节点默认放在画布内容右侧，不会自动加入镜头分组；需要时在画布上拖进对应分组。

### 5.11 长片

- 单段上限约 10 秒
- 第 2 段起用上一段最后一帧或整段视频做参考
- 每段单独生成、单独验收、单独回推
- 最后用 ffmpeg 拼接；不同尺寸/编码先统一转码

---

## 6. 常见故障排查

| 现象 | 先检查 | 处理 |
|---|---|---|
| 18610 连不上 | 服务是否启动、端口是否占用 | 看 `canvas-data\logs\muse2api.*.log`，确认 `.venv` 和 Chrome 路径 |
| `/readyz` 账号为 0 | 浏览器扩展是否导入成功 | 重新登录 muse.ai，再用扩展导入；然后在 `/admin` 点“测试” |
| `/v1/models` 正常但生成失败 | 账号是否可用、额度、上游是否过载 | 先看账号测试和任务状态；超时只按 task id 查 |
| `/studio` 提示 401 | Key 是否与 `.env` 一致、服务是否重启 | 在 `/studio` 重新保存 Key，不要放进 URL |
| `canvas_ok: false` | 17371 服务是否启动 | 先启动 Infinite Canvas |
| `canvas_page_open: false` | 画布页面是否打开 | 打开 `http://127.0.0.1:17371` 并进入具体项目 |
| `CANVAS_NOT_OPEN` | 页面 WebSocket 是否断开 | 刷新画布页面，不要重启数据服务 |
| 导出没有镜头 | 分组标题是否可识别 | 改成 `镜头01...` / `Shot 01...` / `Scene 1...` |
| 提示词为空 | 组内是否有文本节点 | 加“提示词”文本节点，或用 `project prompt` 写入 |
| 参考图 404 | 画布节点存储键是否失效 | 重新上传/生成后再导出 |
| `image --project` 生成了图但没登记 | 项目包是否在生成前就存在 | 先按 5.2 导出项目包，再带 `--project` 生成；已下载的图可先保留，不要重复生成 |
| 锚点 `source.tool` 不是 `muse-image` | 是否在回填后重新 `export --force` | 用备份恢复锚点数组，或换新 slug 重做；生成前用 5.6 的硬检查 |
| `start-canvas.bat` 闪退 | bat 里是否还是旧机器的 npx 路径 | 改 `canvas-data\start-canvas.bat`，或直接用 4.2 节的 `npx` 命令 |
| Git 里出现 `channels.json` | 是否忽略 `canvas-data/private/` | 从索引移除并检查历史；Key 已泄露就立即更换 |
| JSON dry-run 没看到“未提交” | 是否用了 `--json` | 检查 `dry_run: true`，或去掉 `--json` 看中文提示 |
| 任务超时 | 是否已真实提交 | 只按 task id 查询，绝不重复提交 |

---

## 7. 能力边界与合规提醒

这套流程能提高生产效率，但不能承诺模型做不到的事：

- **不承诺锁脸**：参考图可能不像，跨段可能换脸
- **不保证跨段完全一致**：长片要靠分段、首帧承接、关键词复用和人工筛选
- **不保证实际时长**：以成片元数据和播放结果为准
- **不保证音频/口型同步**：必须人工终验
- **不能把“任务完成”当成“画面正确”**：必须抽帧检查

MUSE2API 通过网页自动化接入 muse.ai，不是官方 API。使用前请确认：

- 你只操作自己有权使用的账号
- 遵守 muse.ai 的服务条款和所在地法律
- 不公开分享账号、Cookie、API Key
- 不把本地管理页暴露到公网
- 不把非官方接入包装成官方能力

第三方项目与许可证：

- MUSE2API：MIT
- Infinite Canvas：MIT
- `muse-video-preproduction`：MIT
- `muse-video-prompt`：MIT
- `apimodels/muse-video-prompts`：CC BY 4.0，引用或改编时保留原作者和来源

---

## 8. 一页速查

```powershell
# 1. 启动全部服务
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1

# 2. 检查 MUSE2API 与项目级 Skill
.venv\Scripts\python.exe tools\muse_studio.py doctor
.venv\Scripts\python.exe tools\muse_studio.py library --query "黑猫" --limit 1

# 3. 检查画布与桥接
.venv\Scripts\python.exe tools\muse_canvas.py doctor --json
.venv\Scripts\python.exe tools\muse_canvas.py board --json

# 4. 画布搭镜头骨架后，先导出项目包
.venv\Scripts\python.exe tools\muse_canvas.py export `
  --slug my-film --duration 10 --size 9:16 --force --json

# 5. 项目包存在后，再生成并登记锚点
.venv\Scripts\python.exe tools\muse_studio.py image `
  --prompt-file .\workbench-data\projects\my-film\plan\anchors\anchor-01-character.txt `
  --size 9:16 --name 角色三视图 --role character --project my-film --json

# 6. 需要时把锚点回填画布；回填后不要重新 export --force
.venv\Scripts\python.exe tools\muse_canvas.py import `
  --project my-film --anchors-only --json

# 7. 检查项目包、来源与提示词
.venv\Scripts\python.exe tools\muse_studio.py project show my-film --json
.venv\Scripts\python.exe tools\muse_studio.py project prompt my-film `
  --shot 1 --prompt-file .\shot-01-prompt.txt

# 8. 单镜 dry-run
.venv\Scripts\python.exe tools\muse_studio.py project video my-film `
  --shot 1 --dry-run --json

# 9. 用户确认后再真实提交
.venv\Scripts\python.exe tools\muse_studio.py project video my-film `
  --shot 1 --wait --out .\workbench-data\projects\my-film\output --json

# 10. 结果回推画布
.venv\Scripts\python.exe tools\muse_canvas.py push `
  --project my-film --shot 1 `
  --file .\workbench-data\projects\my-film\output\<clip>.mp4 `
  --title "镜头01 结果 v1" --json
```

如果只记住一句话：**先用 MUSE2API 把网页能力变成稳定接口，再用 Skill 把方法论固化，最后用无限画布把视觉决策和生成执行串起来。**
