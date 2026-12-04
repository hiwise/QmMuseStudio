# QmMuseStudio Agent 红线

## 生图

- 所有 Muse 项目的角色三视图、定妆照、场景图、风格板、首帧、分镜图，必须通过本地 MUSE2API 的 `muse-image` 生成：
  `.venv\Scripts\python.exe tools\muse_studio.py image ...`
- 禁止调用 Codex 自带 `image_gen` / `image_gen.imagegen`，也禁止任何非 Muse 的生图工具替代。
- 项目锚点 `project.json > anchors[].source.tool` 必须是 `muse-image`。发现 `image_gen` 立即隔离并从 `anchors` 移除，不得提交视频任务。

## 视频

- 未经用户明确确认，不提交真实视频任务，不消耗 Muse 额度。
- 不自动重试已提交任务；超时只按 task id 查询。
- 不承诺锁脸，不承诺跨段一致。

## 画布

- 不直接修改 `canvas-data` 底层数据。
- 画布页面必须打开，再执行 `export` / `push` / `import`。
