# QmMuseStudio

**简体中文** · [English](README.en.md)

QmMuseStudio 是一个本地 Muse 视频创作工作区，可以配合 Codex 或其他 Agent Harness 使用。它集成了 MUSE2API 网关、用于设计和生成镜头的全能参考工作台、Infinite Canvas 无限画布，以及四个项目级 Skill。

## 通过 Agent Harness 一键安装

把仓库地址发给 Codex 或其他能在你电脑上执行命令的 Agent Harness。可以直接复制下面这段安装指令。

```text
请在本机安装 https://github.com/hiwise/QmMuseStudio。克隆仓库后，阅读 AGENT-SETUP.md，运行 python bootstrap.py --start --json，并告诉我还有哪些步骤需要在浏览器里完成。
```

也可以在终端安装，需要 Git 和 Python 3.10 或更高版本。请使用 Chrome、Chromium 或 Edge 登录 Muse。无限画布另外需要 Node.js 22 或更高版本，抽帧和拼接视频需要 FFmpeg 和 ffprobe。

```bash
git clone https://github.com/hiwise/QmMuseStudio.git
cd QmMuseStudio
python bootstrap.py --start --json
```

安装器会创建 `.venv`、安装依赖、按需创建 `.env` 和本地 `MUSE2API_KEY`，并启动 Muse 网关。JSON 报告会列出待完成的人工步骤。退出码 `0` 表示自检通过，`1` 表示仍有人工步骤，`2` 表示安装失败或缺少必要环境。运行 `python bootstrap.py --check --json` 可进行只读自检。[Harness 安装说明](AGENT-SETUP.md)

## 首次使用

1. 在浏览器登录 Muse。在 Chrome 或 Edge 的扩展管理页选择「加载已解压的扩展程序」，选中仓库里的 `extension/` 目录。用扩展把登录态导入本地网关，再到账号管理页测试刚导入的账号。[Muse](https://muse.ai/) · [本地账号管理](http://127.0.0.1:18610/admin)
2. 打开全能参考工作台，整理参考素材、准备镜头提示词和查看生成结果。[本地工作台](http://127.0.0.1:18610/studio)
3. 使用无限画布时，Windows 下运行 `start.bat`，其他平台在仓库根目录运行下方命令。进入具体画布项目，执行 `export`、`import` 或 `push` 时保持该页面打开。[本地无限画布](http://127.0.0.1:17371)

```bash
npx -y @basketikun/infinite-canvas@latest serve --data-dir ./canvas-data --port 17371
```

## 策划、生成与验收

| 工具 | 用途 |
| --- | --- |
| 全能参考工作台 | 管理项目锚点和各镜头的图片、视频、音频与文档参考，组装六段式提示词，查看并复用生成的片段。 |
| `tools/muse_studio.py` | 自检服务、搜索内置提示词库、预检镜头请求，以及提交或查询生成任务。 |
| `tools/muse_canvas.py` | 在已打开的画布与项目包之间导入、导出镜头分组和参考素材，并将生成结果推回画布。 |
| `.agents/skills/` | 内置四个 Skill，覆盖前期策划、提示词编写、本地工作台生成和无限画布协作。 |

使用项目虚拟环境运行 CLI。Windows 使用 `.venv\Scripts\python.exe`，macOS 或 Linux 使用 `.venv/bin/python`。先执行 `tools/muse_studio.py doctor --json` 自检，再用 `video --dry-run` 预检镜头。项目锚点图使用本地 `muse-image` 生成。提交真实视频任务前须获得用户明确确认。任务超时后，用原任务 ID 查询状态。[项目规则](AGENTS.md)

## 相关文档

- 一键安装和首个项目实操。[从零搭建教程 v3](docs/tutorials/QmMuseStudio-从零搭建教程-v3.md)
- 工作台、CLI 和画布命令。[全能参考工作台指南](docs/MUSE-STUDIO.md)
- 从剧本到成片的完整流程。[制作实战手册](docs/PLAYBOOK.md)

## 开源致谢

感谢以下项目的维护者和贡献者。QmMuseStudio 保留了 MUSE2API 的原始提交历史与许可证，内置提示词库也保留了原作者署名与来源链接。

| 项目 | 在 QmMuseStudio 中的用途 | 许可证 |
| --- | --- | --- |
| [MUSE2API](https://github.com/czg86389-hub/muse2api) | 提供本地 Muse 网关、OpenAI 兼容 API 和账号管理 | MIT |
| [Infinite Canvas](https://github.com/basketikun/infinite-canvas) | 提供素材编排、镜头分组和片段回看所用的无限画布 | MIT |
| [muse-video-skill](https://github.com/LuoJiangYong/muse-video-skill) | 提供项目内 `muse-video-preproduction` 的剧本、分镜和资产策划基础 | MIT |
| [muse-video-prompt-skill](https://github.com/masonmosen/muse-video-prompt-skill) | 提供项目内 `muse-video-prompt` 的提示词结构与单镜验证流程 | MIT |
| [muse-video-prompts](https://github.com/apimodels/muse-video-prompts) | 提供工作台内置的 205 条视频提示词示例 | CC BY 4.0 |

[项目许可证](LICENSE) · [第三方来源与许可证](THIRD_PARTY_NOTICES.md) · [提示词库许可证](vendor/muse-video-prompts/LICENSE)

## 交流与反馈

使用中遇到问题，欢迎在 X 上关注我、交流反馈。[X · @hiwise_aigc](https://x.com/hiwise_aigc)
