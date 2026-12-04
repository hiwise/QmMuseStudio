# X 线程版：把 Muse 接进 Codex

> 发布方式：按 1/13 到 13/13 顺序发线程。若账号支持长文，可以合并成一篇长帖。
> X 不渲染 Markdown，下面正文已去掉反引号，直接复制即可。
> 建议配图：架构图、/admin 账号池、/studio 工作台、Infinite Canvas 镜头分组。所有截图里的账号、Key、头像、Cookie 一律打码。
> 外链建议放在第 1 条回复里，正文尽量不带链接。

## 1/13

我把 Muse 网页版接进了 Codex。

不是让它聊两句，而是把“选材 → 提示词 → 生成 → 验收 → 回推”串成一条可重复的视频生产链。

下面是这次搭建的完整路径。🧵

## 2/13

整套东西可以记成四个角色：

MUSE2API + Skill：网页能力与具体方法
/studio：单镜精修
Infinite Canvas：视觉选材和镜头分组
Codex：用 CLI 和桥接脚本把它们串起来

## 3/13

底座是开源的 MUSE2API（MIT），但不是 muse.ai 官方 API，而是用 Chromium/CDP 驱动网页端。

适合个人技术研究和自己有权使用的账号。别公开账号、Cookie 和管理 Key。

另外，/studio、tools/muse_* 和两个本地 Skill 是这次补的增强层，不在上游仓库里。

## 4/13

安装前置：

Python 3.10+
Node.js 22+
Chrome
FFmpeg / ffprobe

核心步骤：

git clone → 建 .venv → pip install -r requirements.txt → 配 .env → 启动 uvicorn。

本地入口：127.0.0.1:18610

## 5/13

最容易误解的一步：

MUSE2API_KEY 不是 Muse 登录凭证。

它只保护你本地的 API。

真正让 MUSE2API 能访问 Muse 的，是你登录 muse.ai 后导入账号池的 Cookie。

Key 和 Cookie，是两套东西。

## 6/13

账号导入流程：

Chrome 扩展加载 extension/ 目录 → 登录 muse.ai → 扩展里填本地地址和 Key → 读取并导入 → 在 /admin 点“测试”。

“测试”只校验登录态，不生成图片或视频。

## 7/13

本地接口起来后，检查：

/healthz
/readyz
/v1/models

模型只有三个逻辑名：

muse-spark：对话
muse-image：生图 / 改图
muse-video：视频

它们不是 Muse 官方的模型 ID。

## 8/13

接口通了，还要把“怎么做”写下来。

项目级 Skill 放在 .agents/skills/：

preproduction：剧本、分镜、角色卡
prompt：六段式提示词
reference-studio：锚点、参考、生成、验收
canvas-studio：画布、项目包、回推

## 9/13

两个上游 Skill 都是 MIT：

LuoJiangYong/muse-video-skill
masonmosen/muse-video-prompt-skill

用 Codex 的 skill-installer 安装。

两个上游都可能叫 muse-video，本地改名是为了避免路由冲突。

reference-studio 和 canvas-studio 是这次自建的，不在上游。

## 10/13

无限画布用的是：

basketikun/infinite-canvas（MIT）

Node.js 22+，npx 启动：

npx -y @basketikun/infinite-canvas@latest serve --data-dir ... --port 17371

然后把 MUSE2API 配成“Muse 本地”渠道。

## 11/13

接画布不是填个 Base URL 就完了。

生图比例要映射成 aspect_ratio；
参考图要走 multipart 的 /v1/images/edits；
视频要创建任务再轮询。

画布页面必须保持打开，export / push 才能读到实时节点。

初始化脚本会把 Key 明文写进 channels.json，记得加进 .gitignore。

## 12/13

实际生产顺序很关键：

先写策划 → 在画布搭“镜头01…”骨架 → 导出项目包 → 再用 muse-image 生成锚点/分镜图并登记到项目 → 回填画布 → 写六段式提示词 → dry-run → 用户确认 → 生成 → ffprobe + 抽帧 → push 回画布。

不要先生成图片、后建项目包。

## 13/13

最后是红线：

不承诺锁脸；
不保证跨段一致；
超时只按 task id 查，不重复提交；
不公开 Key / Cookie；
不把本地管理页开到公网；
不用 Codex 自带 image_gen 替代 muse-image。

完整命令和边界，我放在公众号长文里。

## 发布补充

### 推荐标签

```text
#Codex #Muse #AI视频 #开源 #工作流
```

### 第 1 条回复可放

```text
MUSE2API：https://github.com/czg86389-hub/muse2api
Infinite Canvas：https://github.com/basketikun/infinite-canvas
前期 Skill：https://github.com/LuoJiangYong/muse-video-skill
提示词 Skill：https://github.com/masonmosen/muse-video-prompt-skill

增强层（/studio、tools/muse_*、本地 Skill）不在上游，本文是搭建实录。
```

### 发布提示

- 每条之间保留空行，避免变成一大段。
- 配图优先用真实截图，不用生成的假界面；截图里的账号、Key、头像、Cookie 全部打码。
- 第 1 条先发，再在回复里补链接，减少正文外链对触达的影响。
- 如果发长帖，把 13 条按顺序合并，标题用“我把 Muse 接进了 Codex”。
- X 正文不要保留 Markdown 反引号；本文件的 `## 1/13` 只是分段标记，发布时不要带上。
