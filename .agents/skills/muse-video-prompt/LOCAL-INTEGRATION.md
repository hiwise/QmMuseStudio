# 本地 MUSE2API 集成

本文件覆盖上游 skill 中与其原宿主环境相关的说法。QmMuseStudio 的实际执行入口是：

- 网页：frontmatter `metadata.qmmuse.studio_entry`
- CLI：`metadata.qmmuse.studio_cli`（`python tools/muse_studio.py`）
- HTTP：`POST /v1/videos` + `GET /v1/videos/{id}`

**命令书写约定（跨平台）**：下面所有命令都写成**单行**，不使用任何续行符（PowerShell 的 `` ` `` 与 bash 的 `\` 互不兼容，单行是两边都能直接粘贴的唯一写法），路径一律用正斜杠。`python` 由安装器保证指向已激活的虚拟环境。

## 一条命令跑单段

```bash
python tools/muse_studio.py video --prompt-file shots/shot-01.md --ref refs/char-anchor.png --ref refs/style-anchor.jpg --ref refs/motion-reference.mp4 --duration 10 --size 9:16 --wait --out workbench-data/outputs
```

先做不消耗额度的校验：

```bash
python tools/muse_studio.py video --prompt "..." --ref refs/char.png --duration 10 --size 9:16 --dry-run
```

查询/恢复已有任务，绝不重新提交：

```bash
python tools/muse_studio.py task <task_id> --wait --download
```

## 参考素材协议

本地接口把参考素材放在 JSON 的 `images` 数组里，按数组顺序上传。提示词用同类序号引用：

```text
[图1] 锁定角色脸型、发型与服装；
[图2] 锁定场景布局与色调；
[视频1] 参考运镜速度、构图变化与剪辑节奏；
[音频1] 参考音色、语速与情绪；
[文档1] 是剧本与逐镜动作表。
```

规则：

1. 最多 10 个附件；单个不超过 40 MiB；合计不超过 100 MiB。
2. `[图N]`、`[视频N]`、`[音频N]`、`[文档N]` 按同类素材的先后顺序编号，不是全局编号。
3. 首帧图放第一张；角色/风格锚点尽量靠前；运动参考放在图片之后。
4. CLI 会读取真实文件并转成 data URL；网页工作台会保留同样的顺序。直接操作上游网页时仍建议使用 ASCII 文件名。
5. 不支持“同一个标记指代多个附件”；需要多个角度就分别写 `[图1]`、`[图2]`。

## 本地能做什么

- 文生视频、单图/多图首帧与参考视频。
- 图片、视频、音频、文档作为参考素材（具体接受范围以 `engine.py` 和上游为准）。
- 5/6/8/10 秒时长请求、`16:9` / `9:16` / `1:1` / `4:3` / `3:4` 画幅。
- 异步任务、任务记录、媒体库与结果下载。
- 长片通过分段生成 + ffmpeg 拼接；不依赖 `resume_from_snapshot_id`。

## 本地不能假设什么

- 不保证人物锁脸；参考图可能不像，跨段可能换脸。
- 不保证实际时长与请求秒数完全一致；以成片元数据为准。
- 不保证音频与口型同步；必须用户终验。
- 不把“接口 completed”当作“画面正确”。必须抽帧、检查文件类型与时长。
- 不要因为网络超时重复提交视频任务；先按 task id 查询。

## 验证清单

1. `result.url` 或任务 `url` 非空，下载文件非空。
2. 下载响应的 `Content-Type` 不是 `text/html`，扩展名以 `.mp4` / `.webm` 为主。
3. 有 `ffprobe` 时读取宽高、时长、音轨；宽高与项目画幅一致。
4. 用 `bin/extract_frames.py` 在开头、中段、结尾各抽一帧；检查人物、服装、场景、文字错误。
5. 多段拼接前确认各段编码、尺寸、时长可用；不同尺寸先统一转码。
6. 把“音频/口型/动作连贯性”明确列为待用户终验项。
