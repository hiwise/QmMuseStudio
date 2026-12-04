# QmMuseStudio 教程与发布稿

| 文件 | 用途 |
|---|---|
| [QmMuseStudio 从零搭建教程 v3](QmMuseStudio-从零搭建教程-v3.md) | 主教程，包含系统全貌、公开仓库地址和 Harness 安装指令 |
| [QmMuseStudio 从零搭建教程 v2](QmMuseStudio-从零搭建教程-v2.md) | 打包完成时的安装教程草稿 |
| [QmMuseStudio 从零搭建教程 v1](QmMuseStudio-从零搭建教程.md) | 原始搭建实录，保留手工配置过程 |
| `微信公众号版-Muse-Codex-无限画布.md` | 公众号叙事版，适合直接粘进编辑器后排版 |
| `X-线程版-Muse-Codex.md` | X 线程稿，按 `1/13` 到 `13/13` 发布 |
| `发布说明.md` | 发布前检查、配图建议、链接与合规提示 |

## 从 v3 开始

1. 把完整包地址或本地项目目录交给 Harness，请它运行安装器。
2. 在本机浏览器导入 Muse 账号登录态并测试，再打开具体画布项目。
3. 按 v3 的 10 秒样例完成预检，确认后生成视频并回填画布。

## 发布前必须确认

1. 截图里没有 API Key、Cookie、账号、客户素材。
2. 文中没有真实 `.env` 内容。
3. 发布前核对完整包克隆地址、安装入口和画布启动方式。
4. 明确写出“非官方接入”，不承诺锁脸或跨段一致。
5. `canvas-data/private/channels/channels.json` 含明文 Key，`data/profiles/` 含浏览器 Cookie，发布前必须确认已被 Git 忽略。
6. 根目录 `.gitignore` 已加入 `canvas-data/private/`、`canvas-data/logs/`、`data/profiles/` 等运行时目录；提交前再用 `git status` 检查一次。
