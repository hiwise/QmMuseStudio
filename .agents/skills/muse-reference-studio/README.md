# Muse Reference Studio

QmMuseStudio 的项目级总编排 skill，串联：

- `muse-video-preproduction`：创意 → 剧本 → 分镜 → Creative Package
- `muse-video-prompt`：六段式提示词 → 单段验证
- 本地 MUSE2API：多模态参考 → 生成 → 轮询 → 下载
- 网页 `/studio`：项目、镜头、锚点、参考台、任务和结果

快速入口：

```bash
python tools/muse_studio.py doctor
python tools/muse_studio.py library --query "男友 POV" --limit 5
```

命令写成单行、不带续行符，PowerShell 与 bash 都能直接粘贴；`python` 由安装器保证指向已激活的虚拟环境。

完整路由与生产流程见 `SKILL.md`（含 9 条强制红线）；工作台说明见 `docs/MUSE-STUDIO.md`；第三方来源见 `THIRD_PARTY_NOTICES.md`。
