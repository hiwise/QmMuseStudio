# 在 QmMuseStudio 中使用 Creative Package

本 skill 负责前期，不负责渲染。它产出的剧本、分镜、角色卡、风格圣经与逐镜提示词，交给本地 `muse-reference-studio` 或网页 `/studio` 执行。

## 推荐交接顺序

1. 用本 skill 完成 Project State / Creative Package。
2. 把项目锚点（角色三视图、场景、风格参考）放到 `refs/`。⚠️ 这些图片必须由 muse-image（`python tools/muse_studio.py image`）生成；`project.json > anchors[].source.tool` 必须是 `muse-image`，发现 `image_gen` 立即隔离并从 `anchors` 移除。详见 `SKILL.md` §素材来源红线。
3. 把逐镜提示词按六段式整理成 `shots/shot-01.md` 等文件。
4. 用 `muse-reference-studio` 或 `tools/muse_studio.py` 提交单段；每段 ≤10 秒。
5. 抽帧验收后，再进入下一段或拼接。

## 导出现有分工脚本

```powershell
python scripts/prompt_assembler.py `
  --input project-state.json `
  --markdown creative-pack.md `
  --format both
```

其他可用脚本：

- `scripts/validate_state.py --input project-state.json --phase 7`：阶段门禁校验。
- `scripts/export_html.py`：导出文学剧本/分镜/编译预览 HTML。
- `scripts/export_xlsx.py`：导出分镜技术表。
- `scripts/storyboard_grid.py`：生成分镜宫格。

## 交给本地生成器

```powershell
python tools/muse_studio.py video `
  --prompt-file shots\shot-01.md `
  --ref refs\char-anchor.png `
  --ref refs\style-anchor.jpg `
  --duration 10 `
  --size 9:16 `
  --wait
```

如果提示词里使用 `[图1]`、`[视频1]`、`[音频1]`、`[文档1]`，`--ref` 的重复顺序必须与编号一致；同类素材按出现顺序编号。最多 10 个，单文件约 40 MiB，总计约 100 MiB。

## 分段与连续性

本地 `/v1/videos` 不暴露 `resume_from_snapshot_id`，因此：

- 每段单独生成，单段 ≤10 秒。
- 下一段把上一段最后一帧导出为 PNG，作为 `[图1]` 首帧参考。
- 也可以把上一段 MP4 作为 `[视频1]` 运动/节奏参考。
- 人物描述、服装、发型、场景关键词逐字复用；不要每段改写。
- 拼接前用 `ffprobe` 确认各段尺寸/编码；不同尺寸先统一转码。

## 验收边界

- 分镜/剧本通过不等于成片通过。
- 生成完成不等于画面正确；必须抽帧并让用户终验声音、口型、动作连贯性。
- 不承诺人物锁脸；跨段一致性是概率问题。
