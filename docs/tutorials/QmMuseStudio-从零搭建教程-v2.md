# 给 Harness 一个 GitHub 地址，装好 QmMuseStudio｜v2

> 这是发布前的 v2 草稿。公开安装地址和完整步骤见 [v3 教程](QmMuseStudio-从零搭建教程-v3.md)。

把 QmMuseStudio 完整包的 GitHub 地址发给 Codex，或发给能在本机执行命令的其他 Agent Harness。它会拉取项目、装好 Python 依赖、启动 Muse 网关并检查安装结果。你只需要在浏览器里完成 Muse 账号授权。要在画布上制作，再打开一个具体的画布项目。

QmMuseStudio 适合把一句创意做成可审核的分镜、参考图和视频。项目包带有 `/studio` 工作台、画布桥接、四个项目级 Skill 和安装器。Muse 网关通过网页自动化接入你自己的 muse.ai 账号。 [MUSE2API 上游项目](https://github.com/czg86389-hub/muse2api)

## 1. 把这段话发给 Harness

> **完整包下载地址待补。** 当前核对到的 GitHub 链接指向上游 MUSE2API，完整包的公开下载地址尚未核验。拿到包含 `bootstrap.py` 和 `AGENT-SETUP.md` 的完整包仓库地址后，把它填进下面第一行。已经有完整项目目录的话，可以直接把该目录交给 Harness。

```text
请在这台电脑安装 QmMuseStudio。完整包地址或本地项目目录为【填入地址或目录】。
如果我给的是 GitHub 地址，先克隆仓库。然后在完整项目根目录读取 AGENTS.md 和 AGENT-SETUP.md，执行 python bootstrap.py --start --json。
根据报告处理依赖和启动问题。找到四个项目级 Skill 后，在该目录打开工作区。如果这个 Harness 需要手动注册 Skill，请告诉我如何在当前工作区加载。
如果需要我登录 Muse 或导入会话，请告诉我打开哪个页面。请勿在对话里显示 Key 或 Cookie，也不要提交生成任务。
如果我要用无限画布，请按教程启动画布。等打开具体画布项目后，再检查两个 doctor 命令。最后告诉我网关、账号和画布各自的就绪状态。
```

建议用一台能打开浏览器的本地电脑。Harness 需要有 Git、Python 3.10 或更高版本和 Chrome、Chromium 或 Edge。使用无限画布还需要 Node.js 22 或更高版本和 `npx`。抽帧和拼接需要 `ffmpeg`、`ffprobe`。本教程的终端示例使用 Windows PowerShell。 [Infinite Canvas 安装说明](https://github.com/basketikun/infinite-canvas#本地启动)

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
