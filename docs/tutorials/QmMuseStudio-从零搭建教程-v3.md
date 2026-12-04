# 把 Muse 能力接进 Codex：搭建一条全能 Muse 视频流水线

把 QmMuseStudio 完整包的 GitHub 地址发给 Codex，或发给能在本机执行命令的其他 Agent Harness。它会拉取项目、装好 Python 依赖、启动 Muse 网关并检查安装结果。首次使用时，在浏览器里完成 Muse 账号授权。要在画布上制作，再打开一个具体的画布项目。

## 0. 先看全貌：这套系统由什么组成

一次制作通常从 Harness 对话开始。你在无限画布里挑素材、分好镜头，在 `/studio` 里调整单镜的提示词和参考素材。确认后，Harness 通过本地命令交给 MUSE2API 生成，查到结果并验收后，再把结果放回原画布。

| 组件 | 主要工作 | 从哪里进 |
| --- | --- | --- |
| Codex 或其他本地 Harness | 读取项目级 Skill、写剧本和分镜、调用 CLI、查询任务、抽帧和回填结果。 | 在完整包根目录打开工作区，从当前对话发起任务。 |
| Infinite Canvas | 选素材、按镜头分组、摆放参考图、播放回填的视频。 | [本地无限画布](http://127.0.0.1:17371) |
| 全能参考工作台 | 逐镜调整提示词、角色和场景锚点、参考素材的顺序，也可以手动发起生成。 | [本地工作台 /studio](http://127.0.0.1:18610/studio) |
| MUSE2API | 用你导入的 Muse 登录态发起生成，管理账号池、任务和媒体。 | [本地管理页 /admin](http://127.0.0.1:18610/admin) · [模型列表 /v1/models](http://127.0.0.1:18610/v1/models)（需本地 Key） |

画布存放视觉素材和镜头布局。导出后以项目包里的 `project.json` 和 `shots/` 为准，分别记录参考来源与每镜提示词。`tools/muse_canvas.py` 负责导出、导入和回填，`tools/muse_studio.py` 负责维护项目包、预检、生成和查询。画布页面保持打开时，通过桥接工具操作素材和结果。

MUSE2API 是通过 Chrome 或其他 Chromium 浏览器自动化接入 Muse 的第三方网关，向本地客户端提供 OpenAI 兼容接口。Muse 登录态留在你的本机账号池中，`MUSE2API_KEY` 用于给本地接口鉴权。 [MUSE2API 上游项目](https://github.com/czg86389-hub/muse2api)

### 0.1 用到的开源项目和完整包内容

| 用途 | 项目或组件 | 许可证 |
| --- | --- | --- |
| Muse 网关 | [MUSE2API](https://github.com/czg86389-hub/muse2api) | MIT |
| 视觉选材和镜头编排 | [Infinite Canvas](https://github.com/basketikun/infinite-canvas) | MIT |
| 剧本、分镜和资产策划 | [muse-video-skill](https://github.com/LuoJiangYong/muse-video-skill)，包内 Skill 名为 `muse-video-preproduction` | MIT |
| 视频提示词、抽帧和长片续接 | [muse-video-prompt-skill](https://github.com/masonmosen/muse-video-prompt-skill)，包内 Skill 名为 `muse-video-prompt` | MIT |
| 提示词范例 | [muse-video-prompts](https://github.com/apimodels/muse-video-prompts)，随包放在 `vendor/muse-video-prompts/` | CC BY 4.0 |

QmMuseStudio 在网关的基础上加入 `/studio`、项目包工具、画布桥接和两个编排 Skill（`muse-reference-studio`、`muse-canvas-studio`）。完整包的安装入口是根目录的 `bootstrap.py` 和 `AGENT-SETUP.md`。找安装地址时，以这两个文件为准。 [第三方来源与许可证](../../THIRD_PARTY_NOTICES.md)

查阅源码时，`studio.html`、`studio.css`、`studio.js` 对应工作台页面，`tools/muse_project.py` 定义项目包结构。v1 还记录了 `canvas-data/seed-canvas.mjs`，它用于初始化画布里的模型渠道和自定义脚本。按本文用 CLI 生成再回填的步骤，无需运行渠道初始化脚本。

### 0.2 搭建环境

v1 的搭建记录使用 Windows、Python 3.12.10、Node.js 24.20.0、Chrome、FFmpeg 和 ffprobe 9.0.1、MUSE2API 1.6.14，以及 `@basketikun/infinite-canvas` 1.0.0。安装器要求 Python 3.10 或更高版本，画布要求 Node.js 22 或更高版本。下文使用 Windows PowerShell 示例。 [Infinite Canvas 安装说明](https://github.com/basketikun/infinite-canvas#本地启动)

## 1. 把这段话发给 Harness

公开仓库包含安装器、工作台、项目级 Skill 和画布启动脚本。已有完整项目目录时，可以把下面第一行的仓库地址换成本地目录。 [QmMuseStudio 完整包](https://github.com/hiwise/QmMuseStudio)

```text
请在这台电脑安装 QmMuseStudio，仓库地址如下。
https://github.com/hiwise/QmMuseStudio
如果我给的是 GitHub 地址，先克隆仓库。然后在完整项目根目录读取 AGENTS.md 和 AGENT-SETUP.md，执行 python bootstrap.py --start --json。
根据报告处理依赖和启动问题。找到四个项目级 Skill 后，在该目录打开工作区。如果这个 Harness 需要手动注册 Skill，请告诉我如何在当前工作区加载。
如果需要我登录 Muse 或导入会话，请告诉我打开哪个页面。请勿在对话里显示 Key 或 Cookie，也不要提交生成任务。
如果我要用无限画布，请按教程启动画布。等打开具体画布项目后，再检查两个 doctor 命令。最后告诉我网关、账号和画布各自的就绪状态。
```

在能打开浏览器的本机运行 Harness，提前准备 Git、Python 和 Chrome、Chromium 或 Edge。使用画布还需要 Node.js 和 `npx`。抽帧和拼接需要 `ffmpeg` 和 `ffprobe`。

## 2. 装好后，先验证账号和画布

### 启动 Muse 网关

在完整包根目录运行以下命令。安装器会创建 `.venv`、安装 Python 依赖、准备 `.env` 和本地 Key，随后尝试启动默认监听 `18610` 的网关。

```powershell
python bootstrap.py --start --json
```

退出码 `0` 表示报告没有待处理项，`1` 表示查看 `manual_steps`，`2` 表示应先处理 `blockers` 或 `error`。安装后可以用 `python bootstrap.py --check --json` 复查。想确认网关已经可用，检查 `api_listening` 和 `readyz.status`，并用 `doctor` 检查当前工作区的连接。端口在监听只说明有服务响应。 [安装器说明](../../AGENT-SETUP.md)

### 在浏览器授权 Muse 账号

1. 打开 [本地管理页](http://127.0.0.1:18610/admin)，在页面的 Key 输入框里填项目 `.env` 中的 `MUSE2API_KEY`。
2. 在 Chrome 或 Edge 的扩展管理页面打开开发者模式，加载项目里的 `extension/` 目录。
3. 用同一浏览器窗口登录 [muse.ai](https://muse.ai/)，进入聊天页面。打开扩展，填本地服务地址 `http://127.0.0.1:18610` 和同一个 Key，点击「读取并导入」。
4. 回到管理页，在账号池点击「测试」。之后打开 [全能参考工作台](http://127.0.0.1:18610/studio)，在页面里保存同一个 Key，即可查看镜头提示词和多模态参考。

`MUSE2API_KEY` 用于本地接口鉴权。浏览器扩展导入的登录态用于连接 Muse。把两者留在本机，避免出现在对话、URL、截图或 Git 仓库中。 [浏览器扩展说明](../../extension/README.md)

### 启动无限画布

如果完整包带有 `canvas-data/start-canvas.bat`，Windows 下可在项目根目录运行 `start.bat`，或用 `powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1`。`bootstrap.py --start` 只启动 Muse 网关。画布启动脚本缺失时，可以在另一个 PowerShell 窗口从完整包根目录启动画布。

```powershell
npx.cmd -y @basketikun/infinite-canvas@latest serve --data-dir .\canvas-data --port 17371
```

打开 [无限画布](http://127.0.0.1:17371)，新建或进入一个具体项目，页面地址应为 `/canvas/<项目 ID>`，并保持页面开启。本教程通过 Muse CLI 生成，再把结果送回画布，因此无需先配置画布内置的模型渠道。 [Infinite Canvas 上游项目](https://github.com/basketikun/infinite-canvas)

```powershell
.\.venv\Scripts\python.exe tools\muse_studio.py doctor --json
.\.venv\Scripts\python.exe tools\muse_canvas.py doctor --json
```

安装报告应列出四个 Skill。工作台诊断应显示至少一个可用账号。画布诊断应显示 `canvas_ok: true` 和 `canvas_page_open: true`。账号测试和这些诊断不会提交生图或视频任务。

## 3. 用一条 10 秒短片跑通流程

先在完整包的工作区新开对话。可以把下面这段交给 Harness，也可以照着后面的步骤调整镜头。

```text
用 muse-video-preproduction 策划一条 10 秒、16:9 的纸感动画。一只猫蹲在窗台盯着水杯，水里的倒影抢先眨了眼。先给我文字分镜、参考图清单和声音节拍。
再用 muse-canvas-studio 在当前打开的画布搭一组镜头，导出项目包，校验提示词和画幅。先做 dry-run，等我确认再生成参考图或视频。
```

1. **先搭镜头。** 在画布建一个 `镜头01 窗台` 分组，组内放一个题为「提示词」的文本节点。写明猫和水杯的造型、倒影眨眼的时机、机位和声音。继续前确认当前打开的是这块画布。

   ```powershell
   .\.venv\Scripts\python.exe tools\muse_canvas.py board --json
   .\.venv\Scripts\python.exe tools\muse_canvas.py export --slug window-cat --duration 10 --size 16:9 --no-fallback-offline --json
   ```

2. **先预检，再做定样。** `dry_run: true` 表示只检查本地参数和输入。要做角色定样、场景或首帧时，先有 `project.json`，再用 `muse_studio.py image --project window-cat` 登记 `muse-image` 生成的锚点。确认 `anchors[].source.tool` 为 `muse-image`，再检查参考顺序和最终提示词，重新跑一次预检。锚点登记后保留该项目包，避免 `export --force` 覆盖素材来源。

   ```powershell
   .\.venv\Scripts\python.exe tools\muse_studio.py project video window-cat --shot 1 --dry-run --json
   ```

3. **确认后再生成。** 告诉 Harness「确认生成镜头 01」。真实视频任务会用到 Muse 额度。记下任务 ID，超时就查原任务，避免重复扣费。

   ```powershell
   .\.venv\Scripts\python.exe tools\muse_studio.py project video window-cat --shot 1 --wait --json
   ```

4. **播放验收，再回填。** 文件默认在 `workbench-data/projects/window-cat/output/`。先播放检查倒影眨眼和音效是否踩在同一拍，再让 Harness 将实际 MP4 路径传给 `muse_canvas.py push --project window-cat --shot 1 --file`。保持原画布打开，即可在画布上播放结果。角色稳定性、口型和跨镜衔接以逐镜验收为准。 [工作台和画布命令参考](../MUSE-STUDIO.md)

## 4. 卡在哪一步，就查那一步

| 现象 | 处理 |
| --- | --- |
| 克隆后找不到 `bootstrap.py` 或 `AGENT-SETUP.md` | 核对链接是否指向 QmMuseStudio 完整包和正确分支。 |
| 网关启动后无法使用 | 看 `canvas-data/logs/muse2api.err.log`，确认端口与当前项目匹配。 |
| 管理页提示 `401`，或 `/readyz` 显示 `no_account` | `401` 先检查本地 Key。`no_account` 回到浏览器导入当前登录态，并在账号池测试。 |
| 画布能打开，但诊断显示 `canvas_page_open: false` | 打开具体项目并保持页面开启。若仍失败，确认浏览器、画布桥接和画布服务都在本机。 |
| 已提交的任务超时 | 从输出或管理页找到原任务 ID。运行 `muse_studio.py task <任务 ID> --wait --download` 查询并下载。 |

项目级 Skill 位于 `.agents/skills/`，涵盖前期策划、视频提示词、全能参考工作台和画布协作。可查阅完整制作流程和上游署名信息。 [制作手册](../PLAYBOOK.md) · [第三方许可](../../THIRD_PARTY_NOTICES.md)
