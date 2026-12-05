#!/usr/bin/env python3
"""Local Muse reference-studio CLI for MUSE2API.

The CLI keeps reference ordering explicit, validates the same budgets as the
gateway, submits one video task, persists the task record, and can poll and
download the finished MP4. It never retries a submitted video task.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import mimetypes
import os
import re
import shutil
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, NoReturn

import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import CFG
from tools import muse_project

WORKSPACE_DIR = ROOT / "workbench-data"
TASKS_DIR = WORKSPACE_DIR / "tasks"
OUTPUTS_DIR = WORKSPACE_DIR / "outputs"
PROMPT_LIBRARY = ROOT / "vendor" / "muse-video-prompts" / "prompts.json"

MAX_REFERENCES = 10
MAX_REFERENCE_BYTES = 40 * 1024 * 1024
MAX_TOTAL_BYTES = 100 * 1024 * 1024
SUCCESS_STATES = {"completed", "succeeded", "success"}
FAILURE_STATES = {"failed", "cancelled", "canceled", "error"}
UNKNOWN_STATES = {"unknown"}
DEFAULT_POLL_INTERVAL = 5.0
DEFAULT_WAIT_TIMEOUT = 900.0
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}

MIME_BY_SUFFIX = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".mp4": "video/mp4",
    ".m4v": "video/x-m4v",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".ogg": "audio/ogg",
    ".flac": "audio/flac",
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".csv": "text/csv",
    ".json": "application/json",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".ppt": "application/vnd.ms-powerpoint",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}


class StudioError(RuntimeError):
    """An expected CLI or API error with a user-facing message."""


class VideoSubmissionUnknown(StudioError):
    """A video submission or status is uncertain and must not be retried."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def fail(message: str, code: int = 2) -> NoReturn:
    print(f"错误：{message}", file=sys.stderr)
    raise SystemExit(code)


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass


def normalize_base_url(value: str | None) -> str:
    raw = (value or os.environ.get("MUSE2API_BASE_URL") or
           f"http://127.0.0.1:{CFG.port}").strip()
    raw = raw.rstrip("/")
    if raw.endswith("/v1"):
        raw = raw[:-3]
    if not re.match(r"^https?://", raw, flags=re.I):
        raise StudioError("API 地址必须以 http:// 或 https:// 开头")
    return raw


def api_key() -> str:
    return (os.environ.get("MUSE2API_KEY") or CFG.api_key or "").strip()


def masked_key(key: str) -> str:
    """只报告是否配置与长度，不打印 key 的任何片段。

    doctor 的输出会进入 agent 日志与 CI；泄漏首尾字符等于给暴力枚举省一半工作量。
    """
    if not key:
        return "未配置"
    return f"已配置（{len(key)} 字符）"


def headers(include_auth: bool = True) -> dict[str, str]:
    result = {"Accept": "application/json", "User-Agent": "QmMuseStudio/1.0"}
    key = api_key()
    if include_auth and key:
        result["Authorization"] = f"Bearer {key}"
    return result


def error_text(response: requests.Response) -> str:
    try:
        data = response.json()
    except ValueError:
        data = None
    if isinstance(data, dict):
        for key in ("detail", "error", "message"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
            if isinstance(value, dict):
                nested = value.get("message")
                if isinstance(nested, str) and nested.strip():
                    return nested.strip()
    text = (response.text or "").strip()
    if text:
        return text[:800]
    return f"HTTP {response.status_code}"


def request_json(
    method: str,
    url: str,
    *,
    include_auth: bool = True,
    timeout: float = 60.0,
    video_submission: bool = False,
    **kwargs: Any,
) -> dict[str, Any]:
    try:
        response = requests.request(
            method,
            url,
            headers=headers(include_auth),
            timeout=timeout,
            **kwargs,
        )
    except requests.RequestException as exc:
        if video_submission:
            raise VideoSubmissionUnknown("视频提交状态未知。请在管理页核对任务，勿重新提交。") from exc
        if isinstance(exc, requests.Timeout):
            raise StudioError(f"请求超时：{method} {url}") from exc
        if isinstance(exc, requests.ConnectionError):
            raise StudioError(
                f"无法连接 {url}。请先启动 MUSE2API："
                "powershell -ExecutionPolicy Bypass -File start.ps1"
            ) from exc
        raise StudioError(f"请求失败：{exc}") from exc

    if response.status_code == 401:
        raise StudioError("API Key 无效或未配置。请检查 .env 中的 MUSE2API_KEY")
    if not response.ok:
        if video_submission and response.status_code >= 500:
            raise VideoSubmissionUnknown(f"视频提交返回 HTTP {response.status_code}。请在管理页核对任务，勿重新提交。")
        raise StudioError(
            f"{method} {url} 返回 HTTP {response.status_code}：{error_text(response)}"
        )
    try:
        data = response.json()
    except ValueError as exc:
        if video_submission:
            raise VideoSubmissionUnknown("视频提交返回无法解析的响应。请在管理页核对任务，勿重新提交。") from exc
        raise StudioError(f"{method} {url} 未返回 JSON") from exc
    if not isinstance(data, dict):
        if video_submission:
            raise VideoSubmissionUnknown("视频提交返回无法解析的响应。请在管理页核对任务，勿重新提交。")
        raise StudioError(f"{method} {url} 返回了非对象 JSON")
    return data


def ensure_runtime_dirs() -> None:
    TASKS_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)


def write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(
        prefix=path.name + ".",
        suffix=".tmp",
        dir=str(path.parent),
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def task_path(task_id: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", task_id)[:120]
    return TASKS_DIR / f"{safe}.json"


def read_prompt(args: argparse.Namespace) -> str:
    if args.prompt and args.prompt_file:
        raise StudioError("--prompt 与 --prompt-file 只能二选一")
    if args.prompt_file:
        if args.prompt_file == "-":
            prompt = sys.stdin.read()
        else:
            path = Path(args.prompt_file).expanduser()
            if not path.is_file():
                raise StudioError(f"提示词文件不存在：{path}")
            prompt = path.read_text(encoding="utf-8")
    else:
        prompt = args.prompt or ""
    prompt = prompt.strip()
    if not prompt:
        raise StudioError("需要 --prompt 或 --prompt-file 提供非空提示词")
    return prompt


def guess_mime(path: Path) -> str:
    suffix = path.suffix.lower()
    mime = MIME_BY_SUFFIX.get(suffix)
    if mime:
        return mime
    guessed, _ = mimetypes.guess_type(path.name)
    if guessed and (
        guessed.startswith(("image/", "video/", "audio/", "text/"))
        or guessed == "application/pdf"
        or "officedocument" in guessed
    ):
        return guessed
    allowed = "、".join(sorted({value.split("/", 1)[0] for value in MIME_BY_SUFFIX.values()}))
    raise StudioError(
        f"无法识别参考素材类型：{path.name}。支持图片/视频/音频/文档（{allowed}）"
    )


def reference_kind(mime: str) -> str:
    if mime.startswith("image/"):
        return "image"
    if mime.startswith("video/"):
        return "video"
    if mime.startswith("audio/"):
        return "audio"
    return "document"


def inspect_references(paths: list[str]) -> list[dict[str, Any]]:
    if len(paths) > MAX_REFERENCES:
        raise StudioError(
            f"参考素材最多 {MAX_REFERENCES} 个，当前 {len(paths)} 个"
        )
    result: list[dict[str, Any]] = []
    total = 0
    for index, raw in enumerate(paths, 1):
        path = Path(raw).expanduser()
        if not path.is_file():
            raise StudioError(f"参考素材不存在：{path}")
        size = path.stat().st_size
        if size <= 0:
            raise StudioError(f"参考素材为空文件：{path}")
        if size > MAX_REFERENCE_BYTES:
            raise StudioError(
                f"参考素材过大：{path.name} 为 {size / 1024 / 1024:.1f} MiB，"
                f"单文件上限 {MAX_REFERENCE_BYTES // 1024 // 1024} MiB"
            )
        total += size
        mime = guess_mime(path)
        result.append({
            "index": index,
            "path": str(path.resolve()),
            "name": path.name,
            "mime": mime,
            "kind": reference_kind(mime),
            "bytes": size,
        })
    if total > MAX_TOTAL_BYTES:
        raise StudioError(
            f"参考素材总大小 {total / 1024 / 1024:.1f} MiB，"
            f"超过 {MAX_TOTAL_BYTES // 1024 // 1024} MiB 上限"
        )
    return result


def encode_references(references: list[dict[str, Any]]) -> list[str]:
    encoded: list[str] = []
    for reference in references:
        path = Path(reference["path"])
        payload = base64.b64encode(path.read_bytes()).decode("ascii")
        encoded.append(f"data:{reference['mime']};base64,{payload}")
    return encoded


def kind_counts(references: list[dict[str, Any]]) -> dict[str, int]:
    counts = {"image": 0, "video": 0, "audio": 0, "document": 0}
    for reference in references:
        counts[reference["kind"]] += 1
    return counts


PROMPT_REF_RE = re.compile(r"\[(图|视频|音频|文档)(\d+)\]")
REF_LABEL_KIND = {"图": "image", "视频": "video", "音频": "audio", "文档": "document"}


def validate_prompt_references(prompt: str, references: list[dict[str, Any]]) -> None:
    counts = kind_counts(references)
    required: dict[str, int] = {}
    for label, number in PROMPT_REF_RE.findall(prompt):
        kind = REF_LABEL_KIND[label]
        required[kind] = max(required.get(kind, 0), int(number))
    missing = [
        f"{kind} 需要 {need} 个，实际 {counts.get(kind, 0)} 个"
        for kind, need in required.items()
        if counts.get(kind, 0) < need
    ]
    if missing:
        raise StudioError(
            "提示词引用的参考素材不足："
            + "；".join(missing)
            + "。先用 muse_studio.py image 补齐锚点，禁止用违规或缺失素材提交。"
        )


def describe_references(references: list[dict[str, Any]]) -> str:
    if not references:
        return "无"
    counts = kind_counts(references)
    labels = {"image": "图片", "video": "视频", "audio": "音频", "document": "文档"}
    pieces = [f"{labels[key]} {counts[key]}" for key in labels if counts[key]]
    return "、".join(pieces)


def save_task_record(
    task_id: str,
    prompt: str,
    references: list[dict[str, Any]],
    request_meta: dict[str, Any],
    response: dict[str, Any],
    *,
    existing: dict[str, Any] | None = None,
) -> Path:
    path = task_path(task_id)
    record = existing or {
        "schema_version": 1,
        "task_id": task_id,
        "kind": str(request_meta.get("kind") or "video"),
        "created_at": utc_now(),
        "prompt": prompt,
        "duration": request_meta.get("duration"),
        "size": request_meta.get("size"),
        "references": [
            {
                "index": item["index"],
                "name": item["name"],
                "mime": item["mime"],
                "kind": item["kind"],
                "bytes": item["bytes"],
            }
            for item in references
        ],
        "request": request_meta,
    }
    record["updated_at"] = utc_now()
    record["status"] = response.get("status") or record.get("status") or "queued"
    record["last_response"] = response
    write_json_atomic(path, record)
    return path


def load_task_record(task_id: str) -> dict[str, Any] | None:
    path = task_path(task_id)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def task_status(data: dict[str, Any]) -> str:
    return str(data.get("status") or "").strip().lower()


def task_url(data: dict[str, Any]) -> str:
    candidates: list[Any] = [
        data.get("url"),
        (data.get("result") or {}).get("url") if isinstance(data.get("result"), dict) else None,
        (data.get("video") or {}).get("url") if isinstance(data.get("video"), dict) else None,
    ]
    images = data.get("data")
    if isinstance(images, list) and images and isinstance(images[0], dict):
        candidates.append(images[0].get("url"))
    result = data.get("result")
    if isinstance(result, dict) and isinstance(result.get("video"), dict):
        candidates.append(result["video"].get("url"))
    for candidate in candidates:
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    return ""


def absolute_media_url(base: str, value: str) -> str:
    if re.match(r"^https?://", value, flags=re.I):
        return value
    return f"{base.rstrip('/')}/{value.lstrip('/')}"


def download_media(
    base: str,
    media_url: str,
    task_id: str,
    out_dir: Path,
    *,
    suffixes: set[str] | None = None,
    default_suffix: str = ".mp4",
    filename_stem: str | None = None,
) -> Path:
    if not media_url:
        raise StudioError("任务已完成，但没有返回可下载的媒体地址")
    url = absolute_media_url(base, media_url)
    out_dir.mkdir(parents=True, exist_ok=True)
    allowed = suffixes or {".mp4", ".webm", ".mov", ".m4v"}
    suffix = Path(url.split("?", 1)[0]).suffix.lower()
    if suffix not in allowed:
        suffix = default_suffix
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", filename_stem or task_id)[:80].strip(" .")
    if not safe:
        safe = "media"
    target = out_dir / f"{safe}{suffix}"
    partial = target.with_suffix(target.suffix + ".part")
    try:
        with requests.get(url, stream=True, timeout=180) as response:
            if response.status_code == 401:
                raise StudioError("下载媒体时鉴权失败")
            if not response.ok:
                raise StudioError(
                    f"下载媒体失败：HTTP {response.status_code} {error_text(response)}"
                )
            content_type = (response.headers.get("Content-Type") or "").lower()
            if "text/html" in content_type:
                raise StudioError("媒体地址返回了 HTML，而不是媒体文件")
            with partial.open("wb") as handle:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        handle.write(chunk)
        if not partial.is_file() or partial.stat().st_size <= 0:
            raise StudioError("下载的媒体为空文件")
        partial.replace(target)
        return target
    except requests.RequestException as exc:
        raise StudioError(f"下载媒体失败：{exc}") from exc
    finally:
        if partial.exists():
            partial.unlink(missing_ok=True)


def print_task_summary(data: dict[str, Any], record_path: Path | None = None) -> None:
    task_id = data.get("id") or data.get("task_id") or "?"
    status = task_status(data) or "unknown"
    print(f"任务：{task_id}")
    print(f"状态：{status}")
    url = task_url(data)
    if url:
        print(f"视频：{url}")
    if data.get("error"):
        print(f"错误：{data['error']}")
    if record_path:
        print(f"记录：{record_path}")


def wait_for_task(
    base: str,
    task_id: str,
    *,
    timeout: float,
    poll_interval: float,
    download: bool,
    out_dir: Path,
    json_mode: bool,
    existing: dict[str, Any] | None = None,
) -> int:
    started = time.monotonic()
    last_status = ""
    last_data: dict[str, Any] = {}
    record = existing
    while True:
        elapsed = time.monotonic() - started
        try:
            data = request_json("GET", f"{base}/v1/videos/{task_id}", timeout=60)
        except StudioError as exc:
            raise VideoSubmissionUnknown(f"任务 {task_id} 状态查询失败：{exc}。请按 task id 查询，勿重新提交。") from exc
        last_data = data
        status = task_status(data)
        if status != last_status:
            last_status = status
            if not json_mode:
                print(f"状态：{status or 'unknown'}（已等待 {elapsed:.0f}s）", file=sys.stderr)
        if record is not None:
            record["status"] = status or record.get("status")
            record["updated_at"] = utc_now()
            record["last_response"] = data
            write_json_atomic(task_path(task_id), record)
        if status in SUCCESS_STATES:
            url = task_url(data)
            downloaded = ""
            if download and url:
                target = download_media(base, url, task_id, out_dir)
                downloaded = str(target)
                if record is not None:
                    record["downloaded_path"] = downloaded
                    record["updated_at"] = utc_now()
                    write_json_atomic(task_path(task_id), record)
            if json_mode:
                output = dict(data)
                if downloaded:
                    output["downloaded_path"] = downloaded
                print(json.dumps(output, ensure_ascii=False, indent=2))
            else:
                print_task_summary(data)
                if downloaded:
                    print(f"下载：{downloaded}")
            return 0
        if status in FAILURE_STATES | UNKNOWN_STATES:
            if json_mode:
                print(json.dumps(data, ensure_ascii=False, indent=2))
            else:
                print_task_summary(data)
            return 1
        if elapsed >= timeout:
            if json_mode:
                print(json.dumps({
                    "task_id": task_id,
                    "status": status or "unknown",
                    "error": f"等待超过 {timeout:.0f} 秒",
                    "last_response": data,
                }, ensure_ascii=False, indent=2))
            else:
                print(f"等待超过 {timeout:.0f} 秒；任务仍为 {status or 'unknown'}。"
                      "请在任务记录查看，勿重复提交。", file=sys.stderr)
            return 1
        remaining = max(0.1, timeout - elapsed)
        time.sleep(min(max(0.5, poll_interval), remaining))


def image_item(data: dict[str, Any]) -> dict[str, Any]:
    items = data.get("data")
    if isinstance(items, list) and items and isinstance(items[0], dict):
        return items[0]
    return {}


def save_b64_image(item: dict[str, Any], out_dir: Path, filename_stem: str) -> Path | None:
    raw = item.get("b64_json")
    if not isinstance(raw, str) or not raw.strip():
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", filename_stem)[:80] or "image"
    target = out_dir / f"{safe}.png"
    try:
        target.write_bytes(base64.b64decode(raw))
    except (ValueError, binascii.Error) as exc:
        raise StudioError(f"生图结果 base64 解码失败：{exc}") from exc
    if target.stat().st_size <= 0:
        raise StudioError("生图结果为空文件")
    return target


def wait_for_image_task(
    base: str,
    task_id: str,
    *,
    timeout: float,
    poll_interval: float,
    download: bool,
    out_dir: Path,
    filename_stem: str,
    json_mode: bool,
    existing: dict[str, Any] | None = None,
) -> tuple[int, Path | None]:
    started = time.monotonic()
    last_status = ""
    record = existing
    while True:
        elapsed = time.monotonic() - started
        data = request_json("GET", f"{base}/v1/images/tasks/{task_id}", timeout=60)
        status = task_status(data)
        if status != last_status:
            last_status = status
            if not json_mode:
                print(f"状态：{status or 'unknown'}（已等待 {elapsed:.0f}s）", file=sys.stderr)
        if record is not None:
            record["status"] = status or record.get("status")
            record["updated_at"] = utc_now()
            record["last_response"] = data
            write_json_atomic(task_path(task_id), record)
        if status in SUCCESS_STATES:
            item = image_item(data)
            downloaded: Path | None = None
            if download:
                if item.get("url"):
                    downloaded = download_media(
                        base,
                        str(item["url"]),
                        task_id,
                        out_dir,
                        suffixes=IMAGE_SUFFIXES,
                        default_suffix=".png",
                        filename_stem=filename_stem,
                    )
                elif item.get("b64_json"):
                    downloaded = save_b64_image(item, out_dir, filename_stem)
                else:
                    raise StudioError("生图任务已完成，但没有返回图片地址或 base64")
            if record is not None and downloaded is not None:
                record["downloaded_path"] = str(downloaded)
                record["updated_at"] = utc_now()
                write_json_atomic(task_path(task_id), record)
            output = {
                "task_id": task_id,
                "status": status,
                "url": item.get("url") or "",
                "downloaded_path": str(downloaded) if downloaded else "",
                "record": str(task_path(task_id)),
            }
            if json_mode:
                print(json.dumps(output, ensure_ascii=False, indent=2))
            else:
                print(f"任务：{task_id}")
                print(f"状态：{status}")
                if item.get("url"):
                    print(f"图片：{item['url']}")
                if downloaded:
                    print(f"下载：{downloaded}")
            return 0, downloaded
        if status in FAILURE_STATES:
            if json_mode:
                print(json.dumps(data, ensure_ascii=False, indent=2))
            else:
                print(f"任务：{task_id}")
                print(f"状态：{status}")
                if data.get("error"):
                    print(f"错误：{data['error']}")
            return 1, None
        if elapsed >= timeout:
            if json_mode:
                print(json.dumps({
                    "task_id": task_id,
                    "status": status or "unknown",
                    "error": f"等待超过 {timeout:.0f} 秒；请用 image-task 按 task id 查询",
                }, ensure_ascii=False, indent=2))
            else:
                print(f"等待超过 {timeout:.0f} 秒；任务仍为 {status or 'unknown'}。"
                      "请用 image-task 查询，勿重复提交。", file=sys.stderr)
            return 1, None
        remaining = max(0.1, timeout - elapsed)
        time.sleep(min(max(0.5, poll_interval), remaining))


def command_doctor(args: argparse.Namespace) -> int:
    base = normalize_base_url(args.base)
    key = api_key()
    health = request_json("GET", f"{base}/healthz", include_auth=False, timeout=10)
    models = request_json("GET", f"{base}/v1/models", timeout=10)
    model_ids = [
        item.get("id") for item in models.get("data", [])
        if isinstance(item, dict) and item.get("id")
    ]
    # /healthz 只回答「进程活着」；账号数与浏览器状态在 /readyz。
    # /readyz 无鉴权依赖，缺失时降级为「未报告」而不是让 doctor 失败。
    ready_status = ""
    accounts: Any = None
    browser_running: Any = None
    try:
        ready = request_json("GET", f"{base}/readyz", include_auth=False, timeout=10)
    except StudioError as exc:
        print(f"警告：/readyz 不可用（{exc}）", file=sys.stderr)
    else:
        ready_status = str(ready.get("status") or "")
        accounts = ready.get("accounts")
        browser_running = ready.get("browser_running")
    output = {
        "base_url": base,
        "api_key": masked_key(key),
        "service": health.get("status") or "ok",
        "ready": ready_status == "ready",
        "ready_status": ready_status or "unknown",
        "browser_running": browser_running,
        "accounts": accounts,
        "models": model_ids,
    }
    if args.json:
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        print(f"服务：{output['service']}  {base}")
        print(f"API Key：{output['api_key']}")
        if browser_running is None:
            browser_text = "未报告"
        else:
            browser_text = "运行中" if browser_running else "未运行"
        print(f"浏览器：{browser_text}")
        print(f"账号：{'未报告' if accounts is None else f'{accounts} 个可用'}")
        print(f"就绪：{'是' if output['ready'] else '否'}（{output['ready_status']}）")
        print(f"模型：{', '.join(model_ids) if model_ids else '未返回'}")
    if ready_status == "no_account":
        print(
            "警告：/readyz 返回 no_account；账号池为空，image / video / task 都会失败。"
            "请先登录 https://muse.ai/ 并把 Cookie 导入账号池。",
            file=sys.stderr,
        )
    if "muse-video" not in model_ids:
        print("警告：/v1/models 未返回 muse-video", file=sys.stderr)
    if "muse-image" not in model_ids:
        print("警告：/v1/models 未返回 muse-image；项目锚点必须用 muse-image 生成", file=sys.stderr)
    return 0


PROMPT_START = "<!-- MUSE-PROMPT:START -->"
PROMPT_END = "<!-- MUSE-PROMPT:END -->"


def prompt_value(prompt: str | None, prompt_file: str | None) -> str:
    if prompt and prompt_file:
        raise StudioError("--prompt 与 --prompt-file 只能二选一")
    if prompt_file:
        if prompt_file == "-":
            text = sys.stdin.read()
        else:
            path = Path(prompt_file).expanduser()
            if not path.is_file():
                raise StudioError(f"提示词文件不存在：{path}")
            text = path.read_text(encoding="utf-8")
    else:
        text = prompt or ""
    text = text.strip()
    if not text:
        raise StudioError("提示词不能为空")
    return text


def extract_prompt_block(text: str) -> str:
    match = re.search(
        re.escape(PROMPT_START) + r"(.*?)" + re.escape(PROMPT_END),
        text,
        flags=re.DOTALL,
    )
    return (match.group(1) if match else text).strip()


def replace_prompt_block(text: str, prompt: str) -> str:
    block = f"{PROMPT_START}\n{prompt.strip()}\n{PROMPT_END}"
    match = re.search(
        re.escape(PROMPT_START) + r".*?" + re.escape(PROMPT_END),
        text,
        flags=re.DOTALL,
    )
    if match:
        return text[:match.start()] + block + text[match.end():]
    return text.rstrip() + "\n\n## 最终提示词\n\n" + block + "\n"


def shot_prompt(project_dir: Path, shot: dict[str, Any]) -> str:
    prompt_file = str(shot.get("prompt_file") or "").strip()
    if prompt_file:
        path = (project_dir / prompt_file).resolve()
        try:
            path.relative_to(project_dir.resolve())
        except ValueError:
            path = Path()
        if path.is_file():
            value = extract_prompt_block(path.read_text(encoding="utf-8"))
            if value:
                return value
    return str(shot.get("final_prompt") or "").strip()


def submit_video_task(
    prompt: str,
    references: list[dict[str, Any]],
    *,
    duration: int,
    size: str,
    base: str,
) -> tuple[str, dict[str, Any], Path]:
    if not api_key():
        raise StudioError("未配置 MUSE2API_KEY；请检查 .env 或环境变量")
    request_meta = {
        "model": "muse-video",
        "prompt": prompt,
        "duration": duration,
        "size": size,
        "reference_count": len(references),
        "reference_kinds": kind_counts(references),
    }
    encoded = encode_references(references)
    payload: dict[str, Any] = {
        "model": "muse-video",
        "prompt": prompt,
        "duration": duration,
        "size": size,
        "confirm_submit": True,
    }
    if encoded:
        payload["images"] = encoded
    response = request_json(
        "POST",
        f"{base}/v1/videos",
        json=payload,
        timeout=120,
        video_submission=True,
    )
    task_id = str(response.get("id") or response.get("task_id") or "").strip()
    if not task_id:
        raise VideoSubmissionUnknown("视频响应缺少 task id。请在管理页核对任务，勿重新提交。")
    try:
        path = save_task_record(task_id, prompt, references, request_meta, response)
    except OSError as exc:
        raise VideoSubmissionUnknown(f"任务 {task_id} 已提交，但本地记录写入失败：{exc}。请按 task id 查询。") from exc
    return task_id, response, path


def submit_image_task(
    prompt: str,
    references: list[dict[str, Any]],
    *,
    size: str,
    base: str,
) -> tuple[str, dict[str, Any], Path]:
    if not api_key():
        raise StudioError("未配置 MUSE2API_KEY；请检查 .env 或环境变量")
    non_images = [ref for ref in references if ref["kind"] != "image"]
    if non_images:
        names = "、".join(ref["name"] for ref in non_images[:5])
        raise StudioError(f"生图参考只能是图片；以下素材不是图片：{names}")
    request_meta = {
        "kind": "image",
        "model": "muse-image",
        "prompt": prompt,
        "size": size,
        "n": 1,
        "reference_count": len(references),
        "reference_kinds": kind_counts(references),
    }
    encoded = encode_references(references)
    payload: dict[str, Any] = {
        "model": "muse-image",
        "prompt": prompt,
        "n": 1,
        "size": size,
        "response_format": "url",
        "async": True,
    }
    if encoded:
        payload["images"] = encoded
    response = request_json(
        "POST",
        f"{base}/v1/images/generations",
        json=payload,
        timeout=120,
    )
    task_id = str(response.get("id") or response.get("task_id") or "").strip()
    if not task_id:
        raise StudioError("创建生图任务成功，但响应中没有 task id")
    path = save_task_record(task_id, prompt, references, request_meta, response)
    return task_id, response, path


def project_refs(project_dir: Path, manifest: dict[str, Any], shot: dict[str, Any]) -> list[tuple[Path, dict[str, Any]]]:
    rows: list[tuple[Path, dict[str, Any]]] = []
    for ref in muse_project.refs_for_shot(manifest, shot):
        rows.append((muse_project.ref_path(project_dir, ref), ref))
    return rows


def command_project_list(args: argparse.Namespace) -> int:
    rows = muse_project.list_projects()
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    if not rows:
        print(f"还没有项目包。先运行 tools\\muse_canvas.py export。")
        return 1
    for row in rows:
        print(
            f"{row['slug']} | {row['title']} | {row['shots']} 镜 | "
            f"{row['updated_at'] or '-'}"
        )
        print(f"  {row['dir']}")
    return 0


def command_project_show(args: argparse.Namespace) -> int:
    project_dir = muse_project.resolve_project_dir(args.project)
    manifest = muse_project.load_manifest(project_dir)
    if args.json:
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return 0
    print(muse_project.project_summary(manifest))
    for shot in manifest.get("shots") or []:
        refs = muse_project.token_labels(muse_project.refs_for_shot(manifest, shot))
        print(f"\n{shot.get('title') or shot.get('id')}")
        print(f"  提示词：{len(shot_prompt(project_dir, shot))} 字")
        for ref in refs:
            print(f"  [{ref['token']}] {ref.get('role') or 'other'} | {ref.get('file')}")
    return 0


def command_project_prompt(args: argparse.Namespace) -> int:
    project_dir = muse_project.resolve_project_dir(args.project)
    manifest = muse_project.load_manifest(project_dir)
    shot = muse_project.select_shot(manifest, args.shot)
    text = prompt_value(args.prompt, args.prompt_file)
    shot["final_prompt"] = text
    prompt_file = str(shot.get("prompt_file") or "").strip()
    if prompt_file:
        path = (project_dir / prompt_file).resolve()
        try:
            path.relative_to(project_dir.resolve())
        except ValueError:
            path = Path()
        if path.is_file():
            path.write_text(
                replace_prompt_block(path.read_text(encoding="utf-8"), text),
                encoding="utf-8",
            )
    muse_project.save_manifest(project_dir, manifest)
    if args.json:
        print(json.dumps({
            "project_dir": str(project_dir),
            "shot_id": shot.get("id"),
            "prompt_chars": len(text),
        }, ensure_ascii=False, indent=2))
    else:
        print(f"已写入提示词：{shot.get('title') or shot.get('id')}（{len(text)} 字）")
    return 0


def command_project_add_ref(args: argparse.Namespace) -> int:
    project_dir = muse_project.resolve_project_dir(args.project)
    manifest = muse_project.load_manifest(project_dir)
    shot = muse_project.select_shot(manifest, args.shot)
    path = Path(args.file).expanduser().resolve()
    if not path.is_file():
        raise StudioError(f"参考素材不存在：{path}")
    refs = muse_project.refs_for_shot(manifest, shot)
    if len(refs) >= MAX_REFERENCES:
        raise StudioError(f"参考素材已满 {MAX_REFERENCES} 个")
    mime = guess_mime(path)
    kind = reference_kind(mime)
    if args.anchor and kind == "image":
        raise StudioError("图片锚点需通过 image --project 登记 muse-image 生成结果。")
    refs_dir = project_dir / "refs"
    refs_dir.mkdir(parents=True, exist_ok=True)
    order = max((int(ref.get("order") or 0) for ref in refs), default=0) + 1
    stem = f"{order:03d}_{args.role}_{muse_project.safe_filename(args.name or path.stem)}"
    target = muse_project.unique_path(refs_dir, stem, path.suffix.lower() or ".bin")
    target.write_bytes(path.read_bytes())
    ref = {
        "id": f"ref-local-{order:04d}",
        "file": target.relative_to(project_dir).as_posix(),
        "name": target.name,
        "kind": kind,
        "role": args.role,
        "mime": mime,
        "bytes": target.stat().st_size,
        "order": order,
        "source": {"type": "local", "path": str(path)},
    }
    anchors = manifest.setdefault("anchors", [])
    if args.anchor:
        anchors.append(ref)
    else:
        shot.setdefault("refs", []).append(ref)
    muse_project.save_manifest(project_dir, manifest)
    if args.json:
        print(json.dumps(ref, ensure_ascii=False, indent=2))
    else:
        print(f"已添加参考：{ref['file']}（{kind} / {args.role}）")
    return 0


def command_project_quarantine(args: argparse.Namespace) -> int:
    project_dir = muse_project.resolve_project_dir(args.project)
    manifest = muse_project.load_manifest(project_dir)
    quarantined = muse_project.quarantine_references(manifest)
    if quarantined:
        muse_project.save_manifest(project_dir, manifest)
    if args.json:
        print(json.dumps({"quarantined": quarantined}, ensure_ascii=False, indent=2))
    else:
        print(f"已从活动参考移出 {len(quarantined)} 项，保留原始文件和来源记录。")
    return 0


def command_project_video(args: argparse.Namespace) -> int:
    ensure_runtime_dirs()
    project_dir = muse_project.resolve_project_dir(args.project)
    manifest = muse_project.load_manifest(project_dir)
    muse_project.require_reference_provenance(manifest)
    shot = muse_project.select_shot(manifest, args.shot)
    base = normalize_base_url(args.base)
    override = bool(args.prompt or args.prompt_file)
    prompt = prompt_value(args.prompt, args.prompt_file) if override else shot_prompt(project_dir, shot)
    if not prompt:
        raise StudioError(
            f"{shot.get('title') or shot.get('id')} 还没有最终提示词。"
            f"请编辑 {shot.get('prompt_file') or 'shots/*.md'} 的 MUSE-PROMPT 区块，"
            "或运行 project prompt。"
        )
    refs = project_refs(project_dir, manifest, shot)
    ref_paths = [str(path) for path, _ in refs]
    if args.extra_ref:
        ref_paths.extend(args.extra_ref)
    references = inspect_references(ref_paths)
    if args.extra:
        prompt = f"{prompt.rstrip()}\n\n补充约束：{args.extra.strip()}"
    validate_prompt_references(prompt, references)
    duration = args.duration or int((shot.get("settings") or {}).get("duration") or 10)
    size = args.size or (shot.get("settings") or {}).get("size") or "16:9"
    if duration not in (5, 6, 8, 10):
        raise StudioError("镜头时长必须是 5/6/8/10 秒")
    if size not in ("16:9", "9:16", "1:1", "4:3", "3:4"):
        raise StudioError("画幅必须是 16:9 / 9:16 / 1:1 / 4:3 / 3:4")
    if args.dry_run:
        summary = {
            "dry_run": True,
            "project_dir": str(project_dir),
            "shot_id": shot.get("id"),
            "shot_title": shot.get("title"),
            "base_url": base,
            "prompt_chars": len(prompt),
            "duration": duration,
            "size": size,
            "references": references,
            "prompt_tokens": [
                {"token": ref["token"], "file": ref.get("file"), "role": ref.get("role")}
                for ref in muse_project.token_labels(muse_project.refs_for_shot(manifest, shot))
            ],
        }
        if args.json:
            print(json.dumps(summary, ensure_ascii=False, indent=2))
        else:
            print("校验通过（未提交）")
            print(f"项目：{manifest.get('title')} / {shot.get('title')}")
            print(f"提示词：{len(prompt)} 字")
            print(f"参考素材：{describe_references(references)}，共 {len(references)} 个")
            for item in references:
                print(f"  [{item['index']}] {item['kind']} {item['name']} "
                      f"({item['bytes'] / 1024 / 1024:.2f} MiB)")
            print(f"设置：{size} / {duration}s")
        return 0
    if not args.confirm_submit:
        raise StudioError("真实视频需要用户确认，请确认后添加 --confirm-submit，或使用 --dry-run。")
    task_id, response, record_path = submit_video_task(
        prompt, references, duration=duration, size=size, base=base,
    )
    output = {
        "task_id": task_id,
        "status": response.get("status") or "queued",
        "record": str(record_path),
        "created_at": utc_now(),
    }
    if not args.wait:
        muse_project.update_shot_output(manifest, shot, output)
        muse_project.save_manifest(project_dir, manifest)
        if args.json:
            print(json.dumps(output, ensure_ascii=False, indent=2))
        else:
            print(f"已提交：{task_id}")
            print(f"状态：{output['status']}")
            print(f"记录：{record_path}")
            print("下一步：不要重复提交；按 task id 查询或等待。")
        return 0
    out_dir = Path(args.out).expanduser() if args.out else project_dir / "output"
    code = wait_for_task(
        base,
        task_id,
        timeout=args.timeout,
        poll_interval=args.poll_interval,
        download=not args.no_download,
        out_dir=out_dir,
        json_mode=args.json,
        existing=load_task_record(task_id),
    )
    record = load_task_record(task_id) or {}
    output.update({
        "status": record.get("status") or output.get("status"),
        "url": task_url(record.get("last_response") or {}),
        "path": record.get("downloaded_path") or "",
        "record": str(record_path),
    })
    muse_project.update_shot_output(manifest, shot, output)
    muse_project.save_manifest(project_dir, manifest)
    return code


def command_video(args: argparse.Namespace) -> int:
    ensure_runtime_dirs()
    base = normalize_base_url(args.base)
    prompt = read_prompt(args)
    references = inspect_references(args.ref)
    if args.extra:
        prompt = f"{prompt.rstrip()}\n\n补充约束：{args.extra.strip()}"
    validate_prompt_references(prompt, references)
    if args.dry_run:
        summary = {
            "dry_run": True,
            "base_url": base,
            "prompt_chars": len(prompt),
            "duration": args.duration,
            "size": args.size,
            "references": references,
        }
        if args.json:
            print(json.dumps(summary, ensure_ascii=False, indent=2))
        else:
            print("校验通过（未提交）")
            print(f"提示词：{len(prompt)} 字")
            print(f"参考素材：{describe_references(references)}，共 {len(references)} 个")
            for item in references:
                print(f"  [{item['index']}] {item['kind']} {item['name']} "
                      f"({item['bytes'] / 1024 / 1024:.2f} MiB)")
            print(f"设置：{args.size} / {args.duration}s")
        return 0
    if not args.confirm_submit:
        raise StudioError("真实视频需要用户确认，请确认后添加 --confirm-submit，或使用 --dry-run。")
    task_id, response, path = submit_video_task(
        prompt, references,
        duration=args.duration,
        size=args.size,
        base=base,
    )
    if args.json and not args.wait:
        print(json.dumps({
            "task_id": task_id,
            "status": response.get("status") or "queued",
            "record": str(path),
            "response": response,
        }, ensure_ascii=False, indent=2))
    elif not args.wait:
        print(f"已提交：{task_id}")
        print(f"状态：{response.get('status') or 'queued'}")
        print(f"记录：{path}")
        print("下一步：python tools/muse_studio.py task "
              f"{task_id} --wait --download")
    if not args.wait:
        return 0
    return wait_for_task(
        base,
        task_id,
        timeout=args.timeout,
        poll_interval=args.poll_interval,
        download=not args.no_download,
        out_dir=Path(args.out).expanduser(),
        json_mode=args.json,
        existing=load_task_record(task_id),
    )


def command_task(args: argparse.Namespace) -> int:
    base = normalize_base_url(args.base)
    task_id = args.task_id.strip()
    if not task_id:
        raise StudioError("task id 不能为空")
    data = request_json("GET", f"{base}/v1/videos/{task_id}", timeout=60)
    status = task_status(data)
    record = load_task_record(task_id)
    if record is not None:
        record["status"] = status or record.get("status")
        record["updated_at"] = utc_now()
        record["last_response"] = data
        write_json_atomic(task_path(task_id), record)
    if args.wait and status not in SUCCESS_STATES | FAILURE_STATES | UNKNOWN_STATES:
        return wait_for_task(
            base,
            task_id,
            timeout=args.timeout,
            poll_interval=args.poll_interval,
            download=args.download,
            out_dir=Path(args.out).expanduser(),
            json_mode=args.json,
            existing=record,
        )
    if args.download and status in SUCCESS_STATES:
        url = task_url(data)
        target = download_media(base, url, task_id, Path(args.out).expanduser())
        if record is not None:
            record["downloaded_path"] = str(target)
            record["updated_at"] = utc_now()
            write_json_atomic(task_path(task_id), record)
        if args.json:
            output = dict(data)
            output["downloaded_path"] = str(target)
            print(json.dumps(output, ensure_ascii=False, indent=2))
        else:
            print_task_summary(data)
            print(f"下载：{target}")
        return 0
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print_task_summary(data)
    return 0 if status not in FAILURE_STATES | UNKNOWN_STATES else 1


def image_dimensions(path: Path) -> tuple[int | None, int | None]:
    try:
        data = path.read_bytes()
    except OSError:
        return None, None
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return (
            int.from_bytes(data[16:20], "big"),
            int.from_bytes(data[20:24], "big"),
        )
    if data[:2] == b"\xff\xd8":
        index = 2
        while index + 9 < len(data):
            if data[index] != 0xFF:
                index += 1
                continue
            marker = data[index + 1]
            if marker in (0xD8, 0xD9):
                index += 2
                continue
            length = int.from_bytes(data[index + 2:index + 4], "big")
            if length < 2:
                break
            if marker in {
                0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF,
            }:
                height = int.from_bytes(data[index + 5:index + 7], "big")
                width = int.from_bytes(data[index + 7:index + 9], "big")
                return width, height
            index += 2 + length
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP" and len(data) >= 30:
        if data[12:16] == b"VP8X":
            return (
                1 + int.from_bytes(data[24:27], "little"),
                1 + int.from_bytes(data[27:30], "little"),
            )
    return None, None


def register_generated_asset(
    project: str,
    source_path: Path,
    *,
    name: str,
    role: str,
    shot_selector: str | None,
    task_id: str,
) -> tuple[Path, dict[str, Any]]:
    project_dir = muse_project.resolve_project_dir(project)
    manifest = muse_project.load_manifest(project_dir)
    shot = muse_project.select_shot(manifest, shot_selector) if shot_selector else None
    anchors = manifest.setdefault("anchors", [])
    if not isinstance(anchors, list):
        anchors = []
        manifest["anchors"] = anchors
    target_list = anchors if shot is None else shot.setdefault("refs", [])
    order = max((int(ref.get("order") or 0) for ref in target_list), default=0) + 1
    stem = (
        f"{'anchor' if shot is None else 'shot'}-{order:02d}-"
        f"{muse_project.safe_filename(name or source_path.stem)}"
    )
    refs_dir = project_dir / "refs"
    target = muse_project.unique_path(refs_dir, stem, source_path.suffix.lower() or ".png")
    shutil.copy2(source_path, target)
    width, height = image_dimensions(target)
    ref: dict[str, Any] = {
        "id": f"ref-muse-image-{order:04d}",
        "file": target.relative_to(project_dir).as_posix(),
        "name": name or target.name,
        "kind": "image",
        "role": role,
        "mime": guess_mime(target),
        "bytes": target.stat().st_size,
        "order": order,
        "source": {
            "type": "generated",
            "tool": "muse-image",
            "model": "muse-image",
            "task_id": task_id,
        },
    }
    if width and height:
        ref["width"] = width
        ref["height"] = height
    target_list.append(ref)
    muse_project.save_manifest(project_dir, manifest)
    return target, ref


def command_image(args: argparse.Namespace) -> int:
    ensure_runtime_dirs()
    base = normalize_base_url(args.base)
    prompt = read_prompt(args)
    references = inspect_references(args.ref)
    non_images = [ref for ref in references if ref["kind"] != "image"]
    if non_images:
        names = "、".join(ref["name"] for ref in non_images[:5])
        raise StudioError(f"生图参考只能是图片；以下素材不是图片：{names}")
    if args.shot and not args.project:
        raise StudioError("--shot 需要同时指定 --project")
    if args.dry_run:
        summary = {
            "dry_run": True,
            "base_url": base,
            "model": "muse-image",
            "prompt_chars": len(prompt),
            "size": args.size,
            "references": references,
            "project": args.project or "",
            "shot": args.shot or "",
            "role": args.role,
        }
        if args.json:
            print(json.dumps(summary, ensure_ascii=False, indent=2))
        else:
            print("校验通过（未提交）")
            print("模型：muse-image（本地 MUSE2API）")
            print(f"提示词：{len(prompt)} 字")
            print(f"参考素材：{describe_references(references)}，共 {len(references)} 个")
            print(f"设置：{args.size}")
            if args.project:
                print(f"登记：{args.project} / {'镜头 ' + args.shot if args.shot else '项目锚点'}")
        return 0
    task_id, response, record_path = submit_image_task(
        prompt,
        references,
        size=args.size,
        base=base,
    )
    if args.no_wait:
        output = {
            "task_id": task_id,
            "status": response.get("status") or "queued",
            "record": str(record_path),
        }
        if args.json:
            print(json.dumps(output, ensure_ascii=False, indent=2))
        else:
            print(f"已提交：{task_id}")
            print(f"状态：{output['status']}")
            print(f"记录：{record_path}")
            print(f"下一步：python tools/muse_studio.py image-task {task_id} --wait --download")
        return 0
    out_dir = Path(args.out).expanduser()
    code, downloaded = wait_for_image_task(
        base,
        task_id,
        timeout=args.timeout,
        poll_interval=args.poll_interval,
        download=True,
        out_dir=out_dir,
        filename_stem=args.name or task_id,
        json_mode=args.json,
        existing=load_task_record(task_id),
    )
    if code != 0 or downloaded is None:
        return code
    if args.project:
        target, ref = register_generated_asset(
            args.project,
            downloaded,
            name=args.name or Path(downloaded).stem,
            role=args.role,
            shot_selector=args.shot,
            task_id=task_id,
        )
        if args.json:
            print(json.dumps({
                "task_id": task_id,
                "downloaded_path": str(downloaded),
                "project_ref": ref,
                "project_path": str(target),
            }, ensure_ascii=False, indent=2))
        else:
            print(f"已登记：{ref['file']}（{ref['role']}）")
    return 0


def command_image_task(args: argparse.Namespace) -> int:
    base = normalize_base_url(args.base)
    task_id = args.task_id.strip()
    if not task_id:
        raise StudioError("task id 不能为空")
    if args.wait:
        data = request_json("GET", f"{base}/v1/images/tasks/{task_id}", timeout=60)
        if task_status(data) not in SUCCESS_STATES | FAILURE_STATES:
            return wait_for_image_task(
                base,
                task_id,
                timeout=args.timeout,
                poll_interval=args.poll_interval,
                download=args.download,
                out_dir=Path(args.out).expanduser(),
                filename_stem=args.name or task_id,
                json_mode=args.json,
                existing=load_task_record(task_id),
            )[0]
    data = request_json("GET", f"{base}/v1/images/tasks/{task_id}", timeout=60)
    status = task_status(data)
    item = image_item(data)
    downloaded = ""
    if args.download and status in SUCCESS_STATES:
        if item.get("url"):
            downloaded = str(download_media(
                base,
                str(item["url"]),
                task_id,
                Path(args.out).expanduser(),
                suffixes=IMAGE_SUFFIXES,
                default_suffix=".png",
                filename_stem=args.name or task_id,
            ))
        elif item.get("b64_json"):
            target = save_b64_image(item, Path(args.out).expanduser(), args.name or task_id)
            downloaded = str(target) if target else ""
    output = {
        "task_id": task_id,
        "status": status,
        "url": item.get("url") or "",
        "downloaded_path": downloaded,
    }
    if args.json:
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        print(f"任务：{task_id}")
        print(f"状态：{status or 'unknown'}")
        if output["url"]:
            print(f"图片：{output['url']}")
        if downloaded:
            print(f"下载：{downloaded}")
    return 0 if status not in FAILURE_STATES else 1


def command_library(args: argparse.Namespace) -> int:
    if not PROMPT_LIBRARY.is_file():
        raise StudioError(f"提示词库不存在：{PROMPT_LIBRARY}")
    try:
        prompts = json.loads(PROMPT_LIBRARY.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise StudioError(f"无法读取提示词库：{exc}") from exc
    if not isinstance(prompts, list):
        raise StudioError("提示词库格式不是数组")
    query = (args.query or "").strip().lower()
    category = (args.category or "").strip().lower()
    selected: list[dict[str, Any]] = []
    for item in prompts:
        if not isinstance(item, dict):
            continue
        haystack = " ".join(str(item.get(key, "")) for key in (
            "id", "title_en", "title_zh", "category", "category_en",
            "category_zh", "author", "text", "structure",
        )).lower()
        category_text = " ".join(str(item.get(key, "")) for key in (
            "category", "category_en", "category_zh",
        )).lower()
        if query and query not in haystack:
            continue
        if category and category not in category_text:
            continue
        selected.append(item)
        if len(selected) >= max(1, args.limit):
            break
    if args.json:
        print(json.dumps(selected, ensure_ascii=False, indent=2))
        return 0
    if not selected:
        print("没有匹配的提示词", file=sys.stderr)
        return 1
    print(f"匹配 {len(selected)} 条（显示上限 {args.limit}）")
    for item in selected:
        text = " ".join(str(item.get("text") or "").split())
        print(
            f"\n[{item.get('id', '?')}] {item.get('title_zh') or item.get('title_en') or '无标题'}"
            f" | {item.get('category_zh') or item.get('category') or '-'}"
            f" | {item.get('author') or '未知作者'}"
            f" | {item.get('seconds') or '-'}s"
            f" | {item.get('aspect') or '-'}"
        )
        print(text[:300] + ("…" if len(text) > 300 else ""))
    print("\n来源：apimodels/muse-video-prompts（CC BY 4.0）；作者与原始链接见提示词库页面。")
    return 0


def add_command_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--base",
        default=argparse.SUPPRESS,
        help="MUSE2API 地址，默认 http://127.0.0.1:18610",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=argparse.SUPPRESS,
        help="输出机器可读 JSON",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="muse_studio.py",
        description="QmMuseStudio 本地全能参考工作台 CLI",
    )
    parser.add_argument(
        "--base",
        default=None,
        help="MUSE2API 地址，默认 http://127.0.0.1:18610",
    )
    parser.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    sub = parser.add_subparsers(dest="command", required=True)

    doctor = sub.add_parser("doctor", help="检查服务、密钥与模型")
    add_command_flags(doctor)
    doctor.set_defaults(handler=command_doctor)

    image = sub.add_parser(
        "image",
        help="用本地 MUSE2API 的 muse-image 生成锚点图/场景图（禁止使用 Codex image_gen）",
    )
    image.add_argument("--prompt", default=None, help="生图提示词")
    image.add_argument("--prompt-file", default=None, help="从 UTF-8 文件读取提示词，- 表示 stdin")
    image.add_argument(
        "--ref",
        action="append",
        default=[],
        help="图生图参考，可重复；只接受图片",
    )
    image.add_argument(
        "--size",
        choices=["16:9", "9:16", "1:1", "4:3", "3:4"],
        default="16:9",
    )
    image.add_argument("--out", default=str(OUTPUTS_DIR), help="下载目录")
    image.add_argument("--name", default=None, help="文件名/锚点显示名")
    image.add_argument("--project", default=None, help="生成后登记到项目包")
    image.add_argument("--shot", default=None, help="登记到指定镜头；省略则登记为项目锚点")
    image.add_argument(
        "--role",
        choices=["character", "scene", "style", "other"],
        default="other",
    )
    image.add_argument("--no-wait", action="store_true", help="只提交，不等待")
    image.add_argument("--timeout", type=float, default=DEFAULT_WAIT_TIMEOUT)
    image.add_argument("--poll-interval", type=float, default=DEFAULT_POLL_INTERVAL)
    image.add_argument("--dry-run", action="store_true", help="只校验，不提交")
    add_command_flags(image)
    image.set_defaults(handler=command_image)

    image_task = sub.add_parser("image-task", help="查询、等待或下载已有生图任务")
    image_task.add_argument("task_id")
    image_task.add_argument("--wait", action="store_true")
    image_task.add_argument("--download", action="store_true")
    image_task.add_argument("--out", default=str(OUTPUTS_DIR), help="下载目录")
    image_task.add_argument("--name", default=None, help="下载文件名")
    image_task.add_argument("--timeout", type=float, default=DEFAULT_WAIT_TIMEOUT)
    image_task.add_argument("--poll-interval", type=float, default=DEFAULT_POLL_INTERVAL)
    add_command_flags(image_task)
    image_task.set_defaults(handler=command_image_task)

    video = sub.add_parser("video", help="提交一条 Muse 视频任务")
    video.add_argument("--prompt", default=None, help="直接提供提示词")
    video.add_argument("--prompt-file", default=None, help="从 UTF-8 文件读取提示词，- 表示 stdin")
    video.add_argument(
        "--ref",
        action="append",
        default=[],
        help="参考素材路径，可重复；顺序就是 [图N]/[视频N]/[音频N]/[文档N] 的顺序",
    )
    video.add_argument("--duration", type=int, choices=[5, 6, 8, 10], default=10)
    video.add_argument(
        "--size",
        choices=["16:9", "9:16", "1:1", "4:3", "3:4"],
        default="16:9",
    )
    video.add_argument("--extra", default=None, help="附加到提示词末尾的补充约束")
    video.add_argument("--wait", action="store_true", help="提交后等待并下载 MP4")
    video.add_argument("--no-download", action="store_true", help="等待但不下载")
    video.add_argument("--out", default=str(OUTPUTS_DIR), help="下载目录")
    video.add_argument("--timeout", type=float, default=DEFAULT_WAIT_TIMEOUT)
    video.add_argument("--poll-interval", type=float, default=DEFAULT_POLL_INTERVAL)
    video.add_argument("--dry-run", action="store_true", help="只校验，不提交")
    video.add_argument("--confirm-submit", action="store_true", help="显式确认提交真实视频任务")
    add_command_flags(video)
    video.set_defaults(handler=command_video)

    task = sub.add_parser("task", help="查询、等待或下载已有任务")
    task.add_argument("task_id")
    task.add_argument("--wait", action="store_true")
    task.add_argument("--download", action="store_true")
    task.add_argument("--out", default=str(OUTPUTS_DIR), help="下载目录")
    task.add_argument("--timeout", type=float, default=DEFAULT_WAIT_TIMEOUT)
    task.add_argument("--poll-interval", type=float, default=DEFAULT_POLL_INTERVAL)
    add_command_flags(task)
    task.set_defaults(handler=command_task)

    library = sub.add_parser("library", help="检索内置的 205 条 Muse 提示词")
    library.add_argument("--query", default=None)
    library.add_argument("--category", default=None)
    library.add_argument("--limit", type=int, default=8)
    add_command_flags(library)
    library.set_defaults(handler=command_library)

    project = sub.add_parser("project", help="按项目包生成/管理镜头")
    project_sub = project.add_subparsers(dest="project_command", required=True)

    project_list = project_sub.add_parser("list", help="列出本地项目包")
    add_command_flags(project_list)
    project_list.set_defaults(handler=command_project_list)

    project_show = project_sub.add_parser("show", help="查看项目包与参考顺序")
    project_show.add_argument("project", help="项目目录或 slug")
    add_command_flags(project_show)
    project_show.set_defaults(handler=command_project_show)

    project_prompt = project_sub.add_parser("prompt", help="写入镜头的最终提示词")
    project_prompt.add_argument("project", help="项目目录或 slug")
    project_prompt.add_argument("--shot", default="1")
    project_prompt.add_argument("--prompt", default=None)
    project_prompt.add_argument("--prompt-file", default=None)
    add_command_flags(project_prompt)
    project_prompt.set_defaults(handler=command_project_prompt)

    project_add_ref = project_sub.add_parser("add-ref", help="给项目或镜头追加参考素材")
    project_add_ref.add_argument("project", help="项目目录或 slug")
    project_add_ref.add_argument("--shot", default="1")
    project_add_ref.add_argument("--file", required=True)
    project_add_ref.add_argument(
        "--role",
        choices=["first", "character", "scene", "style", "motion", "audio", "script", "other"],
        default="other",
    )
    project_add_ref.add_argument("--name", default=None)
    project_add_ref.add_argument("--anchor", action="store_true", help="作为项目锚点而非镜头参考")
    add_command_flags(project_add_ref)
    project_add_ref.set_defaults(handler=command_project_add_ref)

    quarantine = project_sub.add_parser("quarantine", help="隔离来源不合规的参考，保留原文件")
    quarantine.add_argument("project", help="项目目录或 slug")
    add_command_flags(quarantine)
    quarantine.set_defaults(handler=command_project_quarantine)

    project_video = project_sub.add_parser("video", help="按项目包提交一条镜头")
    project_video.add_argument("project", help="项目目录或 slug")
    project_video.add_argument("--shot", default="1")
    project_video.add_argument("--prompt", default=None)
    project_video.add_argument("--prompt-file", default=None)
    project_video.add_argument("--duration", type=int, choices=[5, 6, 8, 10], default=None)
    project_video.add_argument(
        "--size",
        choices=["16:9", "9:16", "1:1", "4:3", "3:4"],
        default=None,
    )
    project_video.add_argument(
        "--extra-ref",
        action="append",
        default=[],
        help="追加参考素材路径，可重复",
    )
    project_video.add_argument("--extra", default=None)
    project_video.add_argument("--wait", action="store_true")
    project_video.add_argument("--no-download", action="store_true")
    project_video.add_argument("--out", default=None, help="默认项目目录下的 output/")
    project_video.add_argument("--timeout", type=float, default=DEFAULT_WAIT_TIMEOUT)
    project_video.add_argument("--poll-interval", type=float, default=DEFAULT_POLL_INTERVAL)
    project_video.add_argument("--dry-run", action="store_true")
    project_video.add_argument("--confirm-submit", action="store_true", help="显式确认提交真实视频任务")
    add_command_flags(project_video)
    project_video.set_defaults(handler=command_project_video)
    return parser


def main(argv: list[str] | None = None) -> int:
    configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except VideoSubmissionUnknown as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    except (StudioError, muse_project.ProjectError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("已取消（已提交的任务不会自动重试）", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
