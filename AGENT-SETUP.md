# 给 Agent Harness 的安装说明

这份文档写给自动化 agent（Codex / Claude Code / 其它 harness）。人类用户请看 [`README.md`](README.md)。

## 一句话

```text
git clone https://github.com/hiwise/QmMuseStudio.git
cd QmMuseStudio
python bootstrap.py --start --json
```

`bootstrap.py` 只用 Python 标准库，不需要先装任何依赖。

## 安装器做什么

| 步骤 | 内容 | 失败时 |
|---|---|---|
| 1 | 检查 Python ≥ 3.10 | 退出码 2，报需要的版本 |
| 2 | 创建 `.venv`（已存在则跳过） | 退出码 2 |
| 3 | `pip install -r requirements.txt` | 退出码 2 |
| 4 | 从 `.env.example` 生成 `.env`，并生成 `MUSE2API_KEY`（`m2a_` 前缀，48 位随机） | 退出码 2 |
| 5 | 把 `.env` 里的本机绝对路径改写成相对仓库根 | 记入报告 |
| 6 | 创建 `data/`、`workbench-data/`、`canvas-data/logs/` | 退出码 2 |
| 7 | `--start` 时后台启动 muse2api（端口 18610） | 60 秒未就绪则告警 |
| 8 | 自检并输出报告 | — |

安装器**不会**调用任何 Muse 生图 / 生视频接口，不消耗额度。

## 退出码契约

| 退出码 | 含义 | harness 该怎么做 |
|---|---|---|
| `0` | 全部就绪，CLI 可直接调用 | 继续执行任务 |
| `1` | 已就绪，但有必须人工完成的步骤 | 把 `manual_steps` 报给用户，然后**停下等用户操作** |
| `2` | 安装失败或环境不满足 | 看 `blockers` / `error`，修环境后重跑 |

`--check --json` 是纯只读自检，不改任何文件，可在安装前后反复调用。

## 报告字段（`--json`）

```json
{
  "root": "仓库根绝对路径",
  "venv_ready": true,
  "env_ready": true,
  "api_key": "已配置（52 字符）",
  "chromium": "浏览器路径或 null",
  "ffmpeg": "路径或 null",
  "node": "路径或 null",
  "api_url": "http://127.0.0.1:18610",
  "canvas_url": "http://127.0.0.1:17371",
  "api_listening": true,
  "canvas_listening": false,
  "skills": ["muse-canvas-studio", "muse-reference-studio", "muse-video-preproduction", "muse-video-prompt"],
  "blockers": [],
  "manual_steps": ["..."],
  "readyz": { "status": "ready", "accounts": 1, "browser_running": true }
}
```

`api_key` 只报告长度，不打印任何片段。真实 key 在 `.env` 里。

## 装完之后：哪些能做，哪些不能

网关启动后，可以自检、搜索提示词和预检。以下命令使用项目的虚拟环境。Windows 使用 `.venv\Scripts\python.exe`，macOS 和 Linux 使用 `.venv/bin/python`：
```bash
.venv/bin/python tools/muse_studio.py doctor --json
.venv/bin/python tools/muse_studio.py library --query "古风" --limit 5
.venv/bin/python tools/muse_studio.py video --prompt-file <file> --ref <img> --duration 10 --dry-run
```

**必须有可用 muse.ai 账号**（否则 `/readyz` 返回 `no_account`）：`image`、`video`、`task`。

**必须有 Node + 画布页面在浏览器里打开**：`python tools/muse_canvas.py export | push | import | delete`。
画布桥接靠本机回环 + Origin/Referer 同源，**跨机或经反向代理会 403**，这是架构约束，配置改不了。

Windows 用根目录的 `start.bat` 启动画布。其他平台可从仓库根目录运行 `npx -y @basketikun/infinite-canvas@latest serve --data-dir ./canvas-data --port 17371`。 [从零搭建教程 v3](docs/tutorials/QmMuseStudio-从零搭建教程-v3.md)

## 必须由人完成的步骤（agent 无法自动完成）

1. **登录 muse.ai 并导入 Cookie**。用 Chrome 扩展（`extension/`）、Tampermonkey 脚本（`tools/muse2api_cookie_importer.user.js`）或 `python tools/get_muse_cookie.py`。导入成功 ≠ 会话有效，要在 `/admin` 页测试。
2. **打开画布页面并保持开启**。`http://127.0.0.1:17371`，页面关掉后 `export` / `push` / `import` 全部失败。
3. **安装 Chrome 扩展**（如走扩展路线）：`chrome://extensions` → 开发者模式 → 加载已解压的扩展 → 选 `extension/`。

## 强制红线（harness 必须遵守）

详见根目录 [`AGENTS.md`](AGENTS.md)，四个 skill 的 `SKILL.md` 里也各有一份完整副本。

- **生图**：角色三视图、定妆照、场景图、风格板、首帧、分镜图**只能**用 `python tools/muse_studio.py image`（MUSE2API `muse-image`）。禁止 `image_gen` / `image_gen.imagegen` 及任何非 Muse 生图工具。
- **锚点**：`project.json > anchors[].source.tool` 必须是 `muse-image`。发现 `image_gen` 立即隔离并从 `anchors` 移除，**不得提交视频任务**（CLI 会硬拒）。
- **视频**：未经用户明确确认**不提交**真实视频任务，不消耗 Muse 额度。
- **不重试**：已提交的任务不自动重试。超时或网络错误只按 task id 查询（`muse_studio.py task <id>`）。
- **画布**：不直接修改 `canvas-data` 底层数据；画布页面必须打开才能 export / push / import。
- **不承诺**：不承诺锁脸，不承诺跨段一致。

## 常见失败与处理

| 症状 | 原因 | 处理 |
|---|---|---|
| `browser_running` / `accounts` 为空 | 旧版 `doctor` 从 `/healthz` 读这两个字段 | 已修；`doctor` 现在读 `/readyz` |
| `/readyz` 返回 `no_account` | 账号池为空 | 人工登录 muse.ai 并导入 Cookie |
| `export` / `push` 报「画布页面没有打开」 | 页面关闭或 WebSocket 断开 | 刷新画布页面，不要重启服务 |
| 画布命令 403 | 经反向代理 / 远程访问 | 必须在本机回环访问画布 |
| `image` / `video` 报「API Key 无效或未配置」 | `.env` 里 `MUSE2API_KEY` 为空 | 重跑 `python bootstrap.py` |
| 抽帧脚本报错 | 缺 `ffprobe` / `ffmpeg` | 装 ffmpeg 并加入 PATH |
| 画布节点尺寸不准 | 缺 `ffprobe`，静默降级为猜测值 | 同上 |

## 退出码（CLI）

`tools/muse_studio.py` 与 `tools/muse_canvas.py`：

| 退出码 | 含义 |
|---|---|
| `0` | 成功 |
| `1` | 任务已提交但失败或超时（**不要重提**，按 task id 查） |
| `2` | CLI 或 API 错误（任务根本没提交） |
| `130` | 被中断 |

区分 1 和 2 很重要：1 代表额度可能已消耗，重提会重复扣费。

## 相关文档

- QmMuseStudio 项目介绍、快速安装和首次使用。[简体中文](README.md) · [English](README.en.md)
- [`docs/MUSE-STUDIO.md`](docs/MUSE-STUDIO.md) — 工作台与 CLI 完整参考
- [`docs/PLAYBOOK.md`](docs/PLAYBOOK.md) — 从剧本到成片的 13 步流程
- [`AGENTS.md`](AGENTS.md) — 红线
- [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) — 第三方许可证（含 `vendor/muse-video-prompts`，CC BY 4.0）
