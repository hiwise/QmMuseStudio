# 来源与改编说明

- 上游仓库：https://github.com/LuoJiangYong/muse-video-skill
- 作者：Hermes Agent + 钱多多
- 安装时提交：`e01a6cf`（2026-09-30，`main` 分支，v0.36.7）
- 许可证：MIT，见同目录 `LICENSE`
- 安装方式：OpenAI `skill-installer`，安装到本项目 `.agents/skills/muse-video-preproduction`

## 本项目中的改动

1. `SKILL.md` 的 frontmatter `name` 改为目录名 `muse-video-preproduction`。
2. 描述明确为“视频前期策划/分镜，不实际渲染”，避免被误解为视频生成器。
3. 增加一处本地工作台说明，指向 `muse-reference-studio`、`/studio` 与 `tools/muse_studio.py`。
4. 新增 `LOCAL-INTEGRATION.md`，说明 Creative Package 如何交给本地 MUSE2API。
5. 上游 README、CONSTITUTION、references、scripts、assets、示例与案例全部保留，未删除作者信息。

上游 skill 原名 `muse-video`，与另一个提示词 skill 同名。本项目为避免路由冲突，使用 `muse-video-preproduction` 作为唯一名称。
