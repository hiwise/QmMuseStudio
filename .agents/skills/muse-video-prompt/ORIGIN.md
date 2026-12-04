# 来源与改编说明

- 上游仓库：https://github.com/masonmosen/muse-video-prompt-skill
- 作者：Mason Mosen
- 安装时提交：`0885b51`（2026-11-05，`master` 分支）
- 许可证：MIT，见同目录 `LICENSE`
- 安装方式：OpenAI `skill-installer`，安装到本项目 `.agents/skills/muse-video-prompt`

## 本项目中的改动

1. `SKILL.md` 的 frontmatter `name` 改为目录名 `muse-video-prompt`，描述改为“Muse 视频提示词与单段验证（适配本地 MUSE2API）”。
2. 生成步骤从原环境的 `media.generate_video` 改为本项目可执行的 `tools/muse_studio.py` 或网页 `/studio`。
3. 长片接续说明改为本地 API 的实际能力：本地不暴露 `resume_from_snapshot_id`，改用上一段最后一帧或结果视频作为参考。
4. 新增 `LOCAL-INTEGRATION.md`，记录本地接口、参考素材顺序、预算与验证清单。
5. 上游 README、CONSTITUTION、references、cases 与脚本均保留，未删除作者信息。

上游 references 中仍可能出现其原始宿主环境的工具名（例如 `media.generate_video`、`cinematic-shot-design`、`ai-director-video-review`）。在本项目中以 `SKILL.md` 和 `LOCAL-INTEGRATION.md` 的说明为准；不存在的工具不得假装调用。
