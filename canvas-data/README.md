# Muse 无限画布本地工作台

基于 `@basketikun/infinite-canvas` 的本地画布，已把 `muse2api` 配置为 OpenAI 兼容渠道。

## 地址与启动

- 画布：<http://127.0.0.1:17371>
- muse2api 管理页：<http://127.0.0.1:18610/admin>
- 启动全部服务（推荐）：双击项目根目录的 `start.bat`，或：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1
```

- `canvas-data\start-all.ps1` 仍可用，会自动转发到根目录的 `start.ps1`。
- 只启动画布：双击 `canvas-data\start-canvas.bat`。
- 停止：结束监听 `17371` 和 `18610` 的两个进程即可。

## 可选的画布模型渠道

在仓库根目录运行命令。默认的项目流程用 Muse CLI 生成，再回填画布。下面是旧版工作台的渠道设置，适合需要从画布界面直接发起生成时参考。

- 渠道名称：`Muse 本地`
- 服务地址：`http://127.0.0.1:18610`
- 分组：`默认分组`
- API Key：使用项目根目录 `.env` 的 `MUSE2API_KEY`，页面只显示“已保存”

| 模型 | 用途 | 调用方式 |
| --- | --- | --- |
| `muse-spark` | 文本 | 内置 `Responses 协议文本` |
| `muse-image` | 生图 / 改图 | 自定义 `Muse 生图 / 改图` |
| `muse-video` | 视频 | 自定义 `Muse 视频` |

自定义脚本保存在 `scripts/state.json`；渠道保存在 `private/channels/channels.json`。

## 安装后自检

- `/readyz` 显示 `ready` 时，网关已有启用的账号。
- 在浏览器打开具体画布后，用 `muse_canvas.py doctor --json` 检查画布连接。
- 首次使用请按 [完整安装教程](../docs/tutorials/QmMuseStudio-从零搭建教程-v3.md) 配置账号和启动服务。

注意：muse2api 抓到的页面文本里同时包含左侧会话列表和右侧项目日志。历史
摘要里可能出现“额度不足”，但它不代表当前生成失败。`engine.py` 的额度判断
只检查当前会话的新气泡和可见 toast，不再扫描整页文本。

画布脚本会把 `/v1/media/...` 相对地址补成渠道的绝对地址；否则画布会报
“未能读取生成结果”。

## 全能参考工作台协作

画布负责视觉选材，`/studio` 负责单镜精修，Codex 负责编排。画布页面必须
保持打开；关闭页面后，`export`/`push` 无法读取或写回节点。

```powershell
# 1. 检查
.venv\Scripts\python.exe tools\muse_canvas.py doctor --json

# 2. 看画布分组和素材
.venv\Scripts\python.exe tools\muse_canvas.py board --json

# 3. 导出为工作台项目包
.venv\Scripts\python.exe tools\muse_canvas.py export `
  --slug demo --duration 10 --size 16:9 --force --json

# 3.1 反向导入：把项目包的镜头、提示词和素材写回当前画布
.venv\Scripts\python.exe tools\muse_canvas.py import --project demo --dry-run --json
.venv\Scripts\python.exe tools\muse_canvas.py import --project demo --json
# 只补项目锚点，不动已有镜头分组
.venv\Scripts\python.exe tools\muse_canvas.py import --project demo --anchors-only --y -420 --json

# `project.json` + `refs/` 给 CLI；`studio-project.json` 可导入 /studio
# 导入后镜头结构和提示词会保留，参考素材需要从 refs/ 重新选择上传

# 4. 在工作台查看参考顺序并写提示词
.venv\Scripts\python.exe tools\muse_studio.py project show demo --json
.venv\Scripts\python.exe tools\muse_studio.py project prompt demo `
  --shot 1 --prompt-file .\shot-01-prompt.txt

# 5. dry-run 后提交
.venv\Scripts\python.exe tools\muse_studio.py project video demo `
  --shot 1 --dry-run --json
.venv\Scripts\python.exe tools\muse_studio.py project video demo `
  --shot 1 --wait --json

# 6. 结果回推画布
.venv\Scripts\python.exe tools\muse_canvas.py push `
  --project demo --shot 1 `
  --file .\workbench-data\projects\demo\output\<clip>.mp4 `
  --title "镜头01 结果 v1" --json
```

画布约定：

- 一个分组 = 一个镜头，标题以 `镜头01` / `分镜 2` / `Shot 03` / `Scene 4` 开头。
- 组内放本镜参考素材；放一个标题含“提示词”/`Prompt`/“分镜”/“脚本”的文本节点，正文就是最终提示词。
- 不在镜头分组里的素材作为项目锚点，自动加到每一镜。
- 锚点 + 单镜参考最多 10 个；参考顺序按首帧、角色、场景、风格、运镜、声音、剧本排列。
- 结果节点留在组内，方便下一轮对比。

回推节点默认放在画布内容右侧，不会自动加入镜头分组；需要时在画布上拖进
对应镜头组。真实提交会消耗 Muse 额度；没有用户确认不要执行。超时只按 task id
查询，不要重复提交。

## 测试命令

文本：

```powershell
$key = ((Get-Content .\.env |
  Where-Object { $_ -match '^MUSE2API_KEY=' }) -split '=',2)[1].Trim()
$h = @{ Authorization = "Bearer $key" }
$body = @{
  model = 'muse-spark'
  messages = @(@{ role = 'user'; content = '只回复两个字：正常' })
  stream = $false
} | ConvertTo-Json -Depth 6
Invoke-RestMethod http://127.0.0.1:18610/v1/chat/completions `
  -Method Post -Headers $h -ContentType 'application/json' -Body $body
```

生图（额度恢复后）：

```powershell
$body = @{
  model = 'muse-image'
  prompt = '一只戴透明宇航头盔的橘猫，电影级灯光，干净背景'
  size = '1:1'
  response_format = 'url'
} | ConvertTo-Json
Invoke-RestMethod http://127.0.0.1:18610/v1/images/generations `
  -Method Post -Headers $h -ContentType 'application/json' -Body $body
```

视频（额度恢复后）：

```powershell
$body = @{
  model = 'muse-video'
  prompt = '一片叶子落下'
  duration = 5
  size = '16:9'
} | ConvertTo-Json
$task = Invoke-RestMethod http://127.0.0.1:18610/v1/videos `
  -Method Post -Headers $h -ContentType 'application/json' -Body $body
do {
  Start-Sleep 5
  $state = Invoke-RestMethod "http://127.0.0.1:18610/v1/videos/$($task.id)" -Headers $h
  $state.status
} while ($state.status -notin @('completed','failed'))
$state
```

## 接入要点

- 生图脚本把画布比例 `options.ratio` 映射为 muse2api 的 `aspect_ratio`，避免
  画布像素尺寸与 Muse 比例不匹配。
- 参考图统一用 multipart 的重复 `image` 字段提交到 `/v1/images/edits`。
- 视频脚本用 JSON 创建 `POST /v1/videos`，再轮询 `GET /v1/videos/{id}`；
  参考图转成 data URL，避免 muse2api 拒绝回环地址。
- Muse 没有真正的蒙版局部重绘；画布里的“改图”本质是参考图再生成。
- 画布每次只生成 1 张，避免 Muse 单账号串行队列把多个请求堆在一起。

## 配置重置

更换 `MUSE2API_KEY` 后，重新生成渠道配置：

```powershell
node .\canvas-data\seed-canvas.mjs
```

脚本会重写 `private/channels/channels.json` 和 `scripts/state.json`，不会删除画布项目。

## 目录

- `workspace.json`：画布工作区标识
- `private/channels/channels.json`：渠道与密钥
- `scripts/state.json`：自定义调用脚本
- `logs/`：服务日志
- `start-all.ps1` / `start-canvas.bat`：启动脚本
