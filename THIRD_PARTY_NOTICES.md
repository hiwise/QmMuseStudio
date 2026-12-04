# 第三方来源与许可证

本文件记录 QmMuseStudio 中新增工作台、skills 与提示词库的来源。上游原始 `LICENSE`、README 与作者信息均保留在对应目录。

## 已安装的项目级 skills

### muse-video-prompt

- 上游：https://github.com/masonmosen/muse-video-prompt-skill
- 作者：Mason Mosen
- 许可证：MIT
- 安装位置：`.agents/skills/muse-video-prompt/`
- 上游许可证：`.agents/skills/muse-video-prompt/LICENSE`
- 本项目改动：frontmatter 名称/描述、生成步骤改为本地 MUSE2API/CLI、长片接续说明、增加 `ORIGIN.md` 与 `LOCAL-INTEGRATION.md`、在 `references/model-notes.md` 与 `references/stitch-workflow.md` 顶部增加本地覆盖说明。

### muse-video-preproduction

- 上游：https://github.com/LuoJiangYong/muse-video-skill
- 作者：Hermes Agent + 钱多多
- 许可证：MIT
- 安装位置：`.agents/skills/muse-video-preproduction/`
- 上游许可证：`.agents/skills/muse-video-preproduction/LICENSE`
- 本项目改动：frontmatter 名称/描述、本地工作台说明、增加 `ORIGIN.md` 与 `LOCAL-INTEGRATION.md`、在 `references/downstream-integration.md` 增加 MUSE2API 路径。

## 已内置的提示词库

### apimodels/muse-video-prompts

- 上游：https://github.com/apimodels/muse-video-prompts
- 整理方：apimodels.app
- 许可证：Creative Commons Attribution 4.0 International（CC BY 4.0）
- 内置位置：`vendor/muse-video-prompts/`
- 许可证：`vendor/muse-video-prompts/LICENSE`
- 来源说明：`vendor/muse-video-prompts/README.zh-CN.md`
- 内容：205 条在 Meta Muse / muse.ai 中实际跑过的视频提示词，原始作者与 X 原帖链接保留在 `prompts.json` 的 `author`、`author_url`、`url` 字段。

使用要求：

- 引用/改编提示词时保留原作者与来源链接。
- 不要把第三方提示词整段照抄后宣称为原创。
- 提示词库中的视频/图片链接仍指向原平台；本项目只内置文本与元数据，不转存这些媒体。
- 上游 README 说明第三方提示词、作者名、商标、图片与视频的权利归各自所有者；CC BY 4.0 不自动授予这些第三方内容的额外权利。

## 已评估但未安装

### useapi/muse-api

- 上游：https://github.com/useapi/muse-api
- 许可证：MIT（见上游 `skills/muse-video/SKILL.md` 的 `license` 字段）
- 未安装原因：依赖 useapi.net 第三方服务、`USEAPI_TOKEN` 与 bash/jq；本项目已有自己的 `muse2api` 网关与 CLI。其参考素材 chaining、错误恢复与提示词约束可继续作为外部参考。

### runapi-ai/muse-video

- 上游：https://github.com/runapi-ai/muse-video
- 未安装原因：依赖 RunAPI CLI、`RUNAPI_API_KEY` 与外部服务；许可证以该仓库为准。本项目的本地入口不需要新增外部依赖。

### imagineVid/Awesome-muse-video-prompts-and-skills

- 上游：https://github.com/imagineVid/Awesome-muse-video-prompts-and-skills
- 许可证：CC BY 4.0（上游明确排除第三方提示词、图片、视频、商标等内容的再授权）
- 未整库安装原因：内容以目录/第三方转载为主，且许可证边界不适合整库内置。作为在线参考保留链接。

### win4r/MuseAI-Skills

- 上游：https://github.com/win4r/MuseAI-Skills
- 未安装原因：体量大且包含运行时快照/第三方二进制，未核实清晰的项目级再分发许可；不适合直接放入当前项目。

### svenkatreddy/universal-video-skills

- 上游：https://github.com/svenkatreddy/universal-video-skills
- 许可证：MIT
- 未安装原因：面向多模型（Muse、Veo、Sora、Kling 等）的通用视频 skill 包，Muse 只是其中一个适配器；与当前项目的 Muse 专用工作流重叠，且没有本地 MUSE2API/画布桥接。保留为外部方法论参考。

## 商标与免责声明

- “Muse”“muse.ai”“Meta”等名称与商标归其各自所有者。
- 本项目不是 Meta、muse.ai、useapi.net、RunAPI、apimodels 或上述 skill 作者的官方项目。
- 第三方接口、模型能力、价格、额度与限制可能变化；以实际服务与官方文档为准。
