#!/usr/bin/env python3
"""Bridge between the local infinite canvas and the Muse reference studio.

The canvas is the visual board. This CLI exports a curated board into a
project package (``project.json`` + ``refs/`` + ``shots/*.md``), and can push a
finished image/video back as a canvas node. It talks to the canvas page through
its local same-origin tool endpoint, so the canvas page must stay open.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, NoReturn
from urllib.parse import quote

import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import muse_project


DEFAULT_CANVAS_BASE = "http://127.0.0.1:17371"
DEFAULT_API_BASE = "http://127.0.0.1:18610"
DEFAULT_DATA_DIR = ROOT / "canvas-data"
MAX_REFS = 10
SHOT_GROUP_RE = re.compile(r"^(?:镜头|分镜|shot|scene)\s*[-_#:：]?\s*\d*", re.IGNORECASE)
PROMPT_TEXT_RE = re.compile(r"(?:提示词|prompt|分镜|脚本|script)", re.IGNORECASE)

MIME_EXT = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/avif": ".avif",
    "image/svg+xml": ".svg",
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/quicktime": ".mov",
    "audio/mpeg": ".mp3",
    "audio/wav": ".wav",
    "audio/ogg": ".ogg",
    "audio/mp4": ".m4a",
    "audio/webm": ".weba",
    "application/pdf": ".pdf",
}

EXT_MIME = {value: key for key, value in MIME_EXT.items()}
EXT_MIME.update({
    ".jpeg": "image/jpeg",
    ".m4v": "video/x-m4v",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".md": "text/markdown",
    ".txt": "text/plain",
})

ROLE_WORDS = {
    "first": ("首帧", "起幅", "第一帧", "first frame", "start frame", "opening"),
    "character": (
        "角色", "人物", "主体", "三视图", "定妆", "脸", "character",
        "portrait", "actor", "actress", "hero", "heroine", "cast",
    ),
    "scene": (
        "场景", "空间", "背景", "环境", "地点", "scene", "environment",
        "location", "set design", "background",
    ),
    "style": (
        "风格", "色调", "光影", "质感", "style", "mood", "color",
        "colour", "look", "reference", "style bible",
    ),
    "motion": (
        "运镜", "运动", "镜头运动", "节奏", "motion", "camera",
        "movement", "pace", "rhythm", "dolly", "pan",
    ),
    "audio": (
        "音频", "声音", "音色", "配音", "台词音", "voice", "audio",
        "sound", "music", "bgm", "sfx",
    ),
    "script": (
        "剧本", "分镜", "台词", "脚本", "script", "storyboard",
        "shot list", "dialogue",
    ),
}

ROLE_LABEL = {
    "first": "首帧",
    "character": "角色",
    "scene": "场景",
    "style": "风格",
    "motion": "运镜",
    "audio": "声音",
    "script": "剧本",
    "other": "参考",
}

ROLE_SENTENCE = {
    "first": "作为首帧/起幅：第一帧构图、姿态和场景关系与它一致。",
    "character": "锁定角色/主体：脸型、发型、肤色、服装、配饰和体型保持一致。",
    "scene": "作为场景参考：保持空间布局、材质、道具与相对位置。",
    "style": "作为风格圣经：统一色彩、光影、材质、镜头质感和后期。",
    "motion": "作为运镜/节奏参考：参考机位运动、动作速度和剪辑点。",
    "audio": "作为声音参考：参考音色、语速、情绪、环境声和音乐氛围。",
    "script": "作为剧本/分镜依据：按其中台词、动作和镜头顺序执行。",
    "other": "作为补充参考。",
}


class CanvasError(RuntimeError):
    """A user-facing canvas or bridge error."""


def fail(message: str, code: int = 2) -> NoReturn:
    print(f"错误：{message}", file=sys.stderr)
    raise SystemExit(code)


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass


def canvas_base(value: str | None = None) -> str:
    raw = (value or os.environ.get("MUSE_CANVAS_BASE_URL") or DEFAULT_CANVAS_BASE).strip()
    raw = raw.rstrip("/")
    if raw.endswith("/v1"):
        raw = raw[:-3]
    if not re.match(r"^https?://", raw, flags=re.IGNORECASE):
        raise CanvasError("画布地址必须以 http:// 或 https:// 开头")
    return raw


def api_base(value: str | None = None) -> str:
    raw = (value or os.environ.get("MUSE2API_BASE_URL") or DEFAULT_API_BASE).strip()
    return raw.rstrip("/")


def headers(base: str, extra: dict[str, str] | None = None) -> dict[str, str]:
    result = {
        "Accept": "application/json",
        "Origin": base,
        "Referer": base + "/",
        "User-Agent": "QmMuseStudio-CanvasBridge/1.0",
    }
    if extra:
        result.update(extra)
    return result


def response_error(response: requests.Response) -> str:
    try:
        data = response.json()
    except ValueError:
        data = None
    if isinstance(data, dict):
        error = data.get("error")
        if isinstance(error, str):
            return error
        if isinstance(error, dict):
            return str(error.get("message") or error.get("code") or error)
        if data.get("message"):
            return str(data["message"])
    text = (response.text or "").strip()
    return text[:500] if text else f"HTTP {response.status_code}"


def request(
    method: str,
    url: str,
    *,
    base: str | None = None,
    timeout: float = 40.0,
    **kwargs: Any,
) -> requests.Response:
    origin = base or DEFAULT_CANVAS_BASE
    request_headers = headers(origin)
    request_headers.update(kwargs.pop("headers", {}) or {})
    try:
        response = requests.request(
            method,
            url,
            headers=request_headers,
            timeout=timeout,
            **kwargs,
        )
    except requests.ConnectionError as exc:
        raise CanvasError(
            f"无法连接 {url}。请先运行 start.ps1，并保持画布页面打开。"
        ) from exc
    except requests.Timeout as exc:
        raise CanvasError(f"请求超时：{method} {url}") from exc
    except requests.RequestException as exc:
        raise CanvasError(f"请求失败：{exc}") from exc
    if response.status_code == 403:
        raise CanvasError(
            "画布拒绝了本地请求（403）。请从本机打开画布页面，"
            "不要在远程/反代环境里使用这个桥接。"
        )
    if not response.ok:
        raise CanvasError(
            f"{method} {url} 返回 HTTP {response.status_code}：{response_error(response)}"
        )
    return response


def request_json(
    method: str,
    url: str,
    *,
    base: str | None = None,
    timeout: float = 40.0,
    **kwargs: Any,
) -> Any:
    response = request(method, url, base=base, timeout=timeout, **kwargs)
    try:
        return response.json()
    except ValueError as exc:
        raise CanvasError(f"{method} {url} 没有返回 JSON") from exc


def canvas_tool(name: str, payload: dict[str, Any] | None = None, *, base: str, timeout: float = 45.0) -> Any:
    data = request_json(
        "POST",
        f"{base}/api/tools",
        base=base,
        timeout=timeout,
        json={"name": name, "input": payload or {}},
    )
    if not isinstance(data, dict):
        raise CanvasError(f"画布工具 {name} 返回了非对象结果")
    if not data.get("ok"):
        raise CanvasError(f"画布工具 {name} 失败：{data.get('error') or data}")
    return data.get("result")


def canvas_health(base: str) -> dict[str, Any]:
    try:
        data = request_json("GET", f"{base}/health", base=base, timeout=5)
    except CanvasError:
        return {"ok": False, "hasCanvas": False, "error": "drawing service offline"}
    return data if isinstance(data, dict) else {"ok": False, "hasCanvas": False}


def unwrap_mapping(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    for key in ("state", "snapshot", "project", "canvas"):
        nested = value.get(key)
        if isinstance(nested, dict):
            return nested
    return value


def first_list(data: dict[str, Any], *keys: str) -> list[Any]:
    for key in keys:
        value = data.get(key)
        if isinstance(value, list):
            return value
    return []


def first_string(data: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


@dataclass
class Node:
    id: str
    type: str
    title: str
    x: float = 0.0
    y: float = 0.0
    width: float = 320.0
    height: float = 240.0
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def group_id(self) -> str:
        value = self.metadata.get("groupId")
        return str(value) if value else ""

    @property
    def prompt(self) -> str:
        value = self.metadata.get("prompt") or self.metadata.get("composerContent")
        return str(value or "").strip()

    @property
    def content(self) -> str:
        return str(self.metadata.get("content") or "").strip()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "title": self.title,
            "position": {"x": self.x, "y": self.y},
            "width": self.width,
            "height": self.height,
            "groupId": self.group_id,
            "prompt": self.prompt,
            "content": self.content,
            "metadata": self.metadata,
        }


@dataclass
class Snapshot:
    project_id: str
    title: str
    nodes: list[Node]
    connections: list[dict[str, Any]]
    selected_ids: list[str]
    client_id: str = ""
    source: str = "live"


def normalize_node(raw: dict[str, Any]) -> Node:
    position = raw.get("position") if isinstance(raw.get("position"), dict) else {}
    metadata = raw.get("metadata") if isinstance(raw.get("metadata"), dict) else {}
    return Node(
        id=str(raw.get("id") or ""),
        type=str(raw.get("type") or "image"),
        title=str(raw.get("title") or "未命名节点"),
        x=float(position.get("x", raw.get("x", 0)) or 0),
        y=float(position.get("y", raw.get("y", 0)) or 0),
        width=float(raw.get("width", 320) or 320),
        height=float(raw.get("height", 240) or 240),
        metadata=metadata,
    )


def snapshot_from_payload(data: dict[str, Any], *, source: str = "live") -> Snapshot:
    data = unwrap_mapping(data)
    raw_nodes = first_list(data, "nodes", "items")
    nodes = []
    for raw in raw_nodes:
        if isinstance(raw, dict) and raw.get("id"):
            nodes.append(normalize_node(raw))
    connections = [item for item in first_list(data, "connections", "edges") if isinstance(item, dict)]
    selected = data.get("selectedIds")
    if not isinstance(selected, list):
        selected = data.get("selection")
    selected_ids = [str(item) for item in selected] if isinstance(selected, list) else []
    project_id = first_string(data, "projectId", "id")
    title = first_string(data, "title", "projectTitle", "name")
    client_id = first_string(data, "clientId")
    return Snapshot(
        project_id=project_id,
        title=title or "无限画布项目",
        nodes=nodes,
        connections=connections,
        selected_ids=selected_ids,
        client_id=client_id,
        source=source,
    )


def live_snapshot(base: str) -> Snapshot:
    health = canvas_health(base)
    if not health.get("ok"):
        raise CanvasError(f"画布服务未启动：{base}")
    if not health.get("hasCanvas"):
        raise CanvasError("画布页面没有打开。请先打开浏览器中的无限画布，再运行导出。")
    data = canvas_tool("canvas_get_state", {"includeConnections": True}, base=base)
    snapshot = snapshot_from_payload(data if isinstance(data, dict) else {}, source="live")
    snapshot.nodes = hydrate_nodes(base, snapshot.nodes)
    if not snapshot.project_id:
        snapshot.project_id = ""
    if not snapshot.nodes:
        raise CanvasError("画布概览为空，或页面尚未准备好。")
    return snapshot


def hydrate_nodes(base: str, nodes: list[Node]) -> list[Node]:
    """The overview omits storage keys; fetch full node details in batches."""
    by_id = {node.id: node for node in nodes}
    ids = [node.id for node in nodes if node.id]
    for offset in range(0, len(ids), 50):
        chunk = ids[offset:offset + 50]
        if not chunk:
            continue
        try:
            result = canvas_tool("canvas_get_nodes", {"ids": chunk}, base=base)
        except CanvasError:
            continue
        raw_nodes = result.get("nodes") if isinstance(result, dict) else result
        if not isinstance(raw_nodes, list):
            continue
        for raw in raw_nodes:
            if not isinstance(raw, dict) or not raw.get("id"):
                continue
            full = normalize_node(raw)
            previous = by_id.get(full.id)
            if previous:
                full.metadata = {**previous.metadata, **full.metadata}
                if not full.title:
                    full.title = previous.title
            by_id[full.id] = full
    return [by_id[node.id] for node in nodes]


def read_project_files(data_dir: Path) -> list[tuple[Path, dict[str, Any]]]:
    directory = data_dir / "projects"
    if not directory.is_dir():
        return []
    rows: list[tuple[Path, dict[str, Any]]] = []
    for path in directory.glob("*.json"):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        value = raw.get("value") if isinstance(raw, dict) and isinstance(raw.get("value"), dict) else raw
        if isinstance(value, dict) and isinstance(value.get("nodes"), list):
            rows.append((path, value))
    return rows


def offline_snapshot(data_dir: Path, project_id: str | None = None) -> Snapshot:
    rows = read_project_files(data_dir)
    if not rows:
        raise CanvasError(f"没有找到画布项目：{data_dir / 'projects'}")
    if project_id:
        rows = [row for row in rows if str(row[1].get("id") or "") == project_id]
        if not rows:
            raise CanvasError(f"找不到画布项目：{project_id}")
    rows.sort(key=lambda row: str(row[1].get("updatedAt") or ""), reverse=True)
    _, value = rows[0]
    nodes = [
        normalize_node(item)
        for item in value.get("nodes") or []
        if isinstance(item, dict) and item.get("id")
    ]
    return Snapshot(
        project_id=str(value.get("id") or ""),
        title=str(value.get("title") or "无限画布项目"),
        nodes=nodes,
        connections=[item for item in value.get("connections") or [] if isinstance(item, dict)],
        selected_ids=[],
        source="offline",
    )


def infer_role(title: str, node_type: str = "image") -> str:
    text = (title or "").lower()
    for role in ("first", "character", "scene", "style", "motion", "audio", "script"):
        if any(word.lower() in text for word in ROLE_WORDS[role]):
            return role
    if node_type == "video":
        return "motion"
    if node_type == "audio":
        return "audio"
    if node_type == "text":
        return "script"
    return "other"


def group_map(nodes: Iterable[Node]) -> dict[str, Node]:
    return {node.id: node for node in nodes if node.type == "group"}


def group_members(nodes: Iterable[Node], group_id: str) -> list[Node]:
    return [node for node in nodes if node.group_id == group_id and node.type != "group"]


def media_items(node: Node, *, all_images: bool = False) -> list[dict[str, Any]]:
    metadata = node.metadata
    rows: list[dict[str, Any]] = []
    if node.type == "image":
        images = metadata.get("images")
        if isinstance(images, list) and images:
            primary = str(metadata.get("primaryImageId") or "")
            selected = [item for item in images if isinstance(item, dict)]
            if primary and not all_images:
                chosen = [item for item in selected if str(item.get("id") or "") == primary]
                selected = chosen or selected[:1]
            elif not all_images:
                selected = selected[:1]
            for item in selected:
                key = str(item.get("storageKey") or "").strip()
                if not key:
                    continue
                rows.append({
                    "storage_key": key,
                    "mime": str(item.get("mimeType") or metadata.get("mimeType") or "").strip(),
                    "width": int(item.get("naturalWidth") or metadata.get("naturalWidth") or 0),
                    "height": int(item.get("naturalHeight") or metadata.get("naturalHeight") or 0),
                    "bytes": int(item.get("bytes") or metadata.get("bytes") or 0),
                    "kind": "image",
                })
        if not rows:
            key = str(metadata.get("storageKey") or "").strip()
            if key:
                rows.append({
                    "storage_key": key,
                    "mime": str(metadata.get("mimeType") or "").strip(),
                    "width": int(metadata.get("naturalWidth") or 0),
                    "height": int(metadata.get("naturalHeight") or 0),
                    "bytes": int(metadata.get("bytes") or 0),
                    "kind": "image",
                })
    elif node.type in ("video", "audio"):
        key = str(metadata.get("storageKey") or "").strip()
        if key:
            rows.append({
                "storage_key": key,
                "mime": str(metadata.get("mimeType") or "").strip(),
                "width": int(metadata.get("naturalWidth") or 0),
                "height": int(metadata.get("naturalHeight") or 0),
                "bytes": int(metadata.get("bytes") or 0),
                "duration_ms": int(metadata.get("durationMs") or 0),
                "kind": node.type,
            })
    return rows


def safe_asset_name(key: str) -> str:
    if re.fullmatch(r"[a-z0-9_-]{1,100}", key):
        return key
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def sniff_mime(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"GIF87a") or data.startswith(b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "audio/wav"
    if data.startswith(b"ID3") or data[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "audio/mpeg"
    if data.startswith(b"OggS"):
        return "audio/ogg"
    if data.startswith(b"\x1a\x45\xdf\xa3"):
        return "video/webm"
    if len(data) >= 12 and data[4:8] == b"ftyp":
        brand = data[8:12]
        if brand in (b"qt  ",):
            return "video/quicktime"
        if brand in (b"M4A ",):
            return "audio/mp4"
        return "video/mp4"
    return ""


def clean_mime(value: str) -> str:
    mime = (value or "").split(";", 1)[0].strip().lower()
    if mime in {"application/octet-stream", "binary/octet-stream"}:
        return ""
    return mime


def local_asset_bytes(data_dir: Path, collection: str, key: str) -> tuple[bytes, str] | None:
    base_name = safe_asset_name(key)
    record_path = data_dir / "assets" / collection / f"{base_name}.json"
    mime = ""
    if record_path.is_file():
        try:
            record = json.loads(record_path.read_text(encoding="utf-8"))
            value = record.get("value") if isinstance(record, dict) else None
            if isinstance(value, dict):
                mime = clean_mime(str(value.get("mime") or ""))
        except (OSError, ValueError):
            pass
    folder = data_dir / "assets" / collection
    candidates = []
    if mime and mime in MIME_EXT:
        candidates.append(folder / f"{base_name}{MIME_EXT[mime]}")
    candidates.extend(sorted(folder.glob(f"{base_name}.*")))
    for path in candidates:
        if not path.is_file() or path.suffix == ".json":
            continue
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if data:
            return data, clean_mime(mime) or sniff_mime(data) or (EXT_MIME.get(path.suffix.lower()) or "")
    return None


def fetch_asset(
    base: str,
    data_dir: Path,
    kind: str,
    key: str,
    hint_mime: str = "",
) -> tuple[bytes, str]:
    collection = "images" if kind == "image" else "media"
    url = f"{base}/api/assets/{collection}/{quote(key, safe='')}"
    try:
        response = request("GET", url, base=base, timeout=90)
        data = response.content
        mime = clean_mime(response.headers.get("Content-Type") or "")
        if data and mime not in {"text/html", "application/json", "text/plain"}:
            return data, mime or clean_mime(hint_mime) or sniff_mime(data)
    except CanvasError:
        pass
    local = local_asset_bytes(data_dir, collection, key)
    if local:
        return local
    raise CanvasError(
        f"无法读取画布素材 {key}。请确认画布页面和本地数据目录可用。"
    )


def extension_for(data: bytes, mime: str, fallback: str = ".bin") -> str:
    mime = clean_mime(mime) or sniff_mime(data)
    return MIME_EXT.get(mime, fallback)


def filter_snapshot(
    snapshot: Snapshot,
    *,
    selected_only: bool = False,
    ids: set[str] | None = None,
    keyword: str = "",
) -> Snapshot:
    nodes = snapshot.nodes
    if selected_only:
        if not snapshot.selected_ids:
            raise CanvasError("当前画布没有选中节点，或离线模式无法读取选区。")
        selected = set(snapshot.selected_ids)
        groups = {node.id for node in nodes if node.id in selected and node.type == "group"}
        nodes = [
            node for node in nodes
            if node.id in selected or (node.group_id and node.group_id in groups)
        ]
    if ids:
        groups = {node.id for node in nodes if node.id in ids and node.type == "group"}
        nodes = [
            node for node in nodes
            if node.id in ids or (node.group_id and node.group_id in groups)
        ]
    if keyword:
        needle = keyword.lower()
        groups = {
            node.id for node in nodes
            if node.type == "group" and needle in node.title.lower()
        }
        nodes = [
            node for node in nodes
            if needle in node.title.lower()
            or needle in node.prompt.lower()
            or (node.group_id and node.group_id in groups)
            or node.id in groups
        ]
    return Snapshot(
        project_id=snapshot.project_id,
        title=snapshot.title,
        nodes=nodes,
        connections=snapshot.connections,
        selected_ids=snapshot.selected_ids,
        client_id=snapshot.client_id,
        source=snapshot.source,
    )


@dataclass
class AssetPlan:
    node: Node
    media: dict[str, Any]
    role: str


def media_plan(nodes: Iterable[Node], role_hint: str = "") -> list[AssetPlan]:
    plans: list[AssetPlan] = []
    for node in nodes:
        if node.type not in ("image", "video", "audio"):
            continue
        role = role_hint if role_hint in ROLE_LABEL else infer_role(node.title, node.type)
        for media in media_items(node):
            plans.append(AssetPlan(node=node, media=media, role=role))
    return plans


def shot_group_ids(nodes: list[Node], all_groups: bool) -> list[str]:
    groups = [node for node in nodes if node.type == "group"]
    if all_groups:
        return [node.id for node in groups]
    return [node.id for node in groups if SHOT_GROUP_RE.search(node.title or "")]


def normalize_shot_title(title: str) -> str:
    text = re.sub(r"^\s*(?:镜头|分镜|shot|scene)\s*[-_#:：]?\s*\d*\s*", "", title or "", flags=re.IGNORECASE)
    return text.strip(" -_#:：") or "未命名镜头"


def prompt_from_texts(texts: list[Node]) -> tuple[str, str]:
    prompts: list[str] = []
    notes: list[str] = []
    for node in texts:
        content = node.content
        if not content:
            continue
        if PROMPT_TEXT_RE.search(node.title or "") or PROMPT_TEXT_RE.search(content[:80]):
            prompts.append(content)
        else:
            notes.append(f"### {node.title}\n{content}")
    return "\n\n".join(prompts).strip(), "\n\n".join(notes).strip()


def build_shot(
    group: Node,
    members: list[Node],
    *,
    duration: int,
    size: str,
) -> tuple[dict[str, Any], list[AssetPlan]]:
    texts = [node for node in members if node.type == "text"]
    prompt, notes = prompt_from_texts(texts)
    plans = media_plan(members)
    shot = {
        "id": "",
        "title": group.title or "镜头",
        "canvas_group_id": group.id,
        "notes": notes,
        "final_prompt": prompt,
        "fields": {},
        "settings": {"duration": duration, "size": size},
        "refs": [],
        "outputs": [],
    }
    return shot, plans


def build_single_shot(
    snapshot: Snapshot,
    nodes: list[Node],
    *,
    duration: int,
    size: str,
) -> tuple[dict[str, Any], list[AssetPlan]]:
    texts = [node for node in nodes if node.type == "text"]
    prompt, notes = prompt_from_texts(texts)
    plans = media_plan(nodes)
    return {
        "id": "",
        "title": f"镜头 01 · {normalize_shot_title(snapshot.title)}",
        "canvas_group_id": "",
        "notes": notes,
        "final_prompt": prompt,
        "fields": {},
        "settings": {"duration": duration, "size": size},
        "refs": [],
        "outputs": [],
    }, plans


def ordered_plans(anchors: list[AssetPlan], shots: list[AssetPlan]) -> list[AssetPlan]:
    rows = [*anchors, *shots]
    priority = {"first": 0, "character": 1, "scene": 2, "style": 3, "script": 4, "other": 5, "motion": 6, "audio": 7}
    return sorted(rows, key=lambda item: (priority.get(item.role, 5), item.node.y, item.node.x))


def materialize_asset(
    plan: AssetPlan,
    *,
    base: str,
    data_dir: Path,
    refs_dir: Path,
    order: int,
    used_names: set[str],
) -> dict[str, Any]:
    data, mime = fetch_asset(
        base,
        data_dir,
        plan.media["kind"],
        plan.media["storage_key"],
        plan.media.get("mime") or "",
    )
    ext = extension_for(data, mime, ".bin")
    title = muse_project.safe_filename(plan.node.title, fallback=ROLE_LABEL.get(plan.role, "reference"))
    stem = f"{order:03d}_{plan.role}_{title}"
    candidate = f"{stem}{ext}"
    counter = 2
    while candidate in used_names:
        candidate = f"{stem}-{counter}{ext}"
        counter += 1
    used_names.add(candidate)
    target = refs_dir / candidate
    target.write_bytes(data)
    return {
        "id": f"ref-{order:04d}",
        "file": target.relative_to(refs_dir.parent).as_posix(),
        "name": target.name,
        "kind": plan.media["kind"],
        "role": plan.role,
        "mime": clean_mime(mime) or sniff_mime(data),
        "bytes": len(data),
        "width": int(plan.media.get("width") or 0),
        "height": int(plan.media.get("height") or 0),
        "order": order,
        "source": {
            "type": "canvas",
            **muse_project.reference_source({"source": plan.node.metadata.get("museReferenceSource")}),
            "project_id": "",
            "node_id": plan.node.id,
            "node_title": plan.node.title,
            "group_id": plan.node.group_id,
            "storage_key": plan.media["storage_key"],
        },
    }


def render_shot_markdown(
    shot: dict[str, Any],
    refs: list[dict[str, Any]],
    *,
    project_title: str,
    group_title: str = "",
) -> str:
    labels = muse_project.token_labels(refs)
    lines = [
        f"# {shot.get('title') or '镜头'}",
        "",
        f"- 项目：{project_title}",
        f"- 画布分组：{group_title or '未分组'}",
        f"- 规格：{(shot.get('settings') or {}).get('size') or '16:9'} / "
        f"{(shot.get('settings') or {}).get('duration') or 10} 秒",
        "",
        "## 参考素材",
        "",
    ]
    if labels:
        for ref in labels:
            role = ref.get("role") or "other"
            lines.append(
                f"- `{ref.get('token')}` {ref.get('name')} | "
                f"{ROLE_LABEL.get(role, '参考')} | {ROLE_SENTENCE.get(role, ROLE_SENTENCE['other'])}"
            )
    else:
        lines.append("- （无参考素材）")
    if shot.get("notes"):
        lines.extend(["", "## 画布备注", "", str(shot["notes"])])
    lines.extend([
        "",
        "## 最终提示词",
        "",
        "<!-- MUSE-PROMPT:START -->",
        str(shot.get("final_prompt") or "").strip(),
        "<!-- MUSE-PROMPT:END -->",
        "",
        "> 只编辑 START/END 之间的内容。留空时 `project video` 会拒绝提交。",
        "",
        "## 六段式检查",
        "",
        "- 主体：逐字复用角色锚点描述",
        "- 动作/节拍：按时间段写 2-3 个动作，不要塞满 10 秒",
        "- 场景/光影：地点、时间、光源方向、色温",
        "- 镜头：景别、机位、运镜、稳定方式",
        "- 声音：环境音、拟音、对白、语气",
        "- 限制：不换脸、不换装、不多指、无水印/字幕",
        "",
    ])
    return "\n".join(lines)


def export_board(args: argparse.Namespace) -> int:
    base = canvas_base(args.canvas_base)
    data_dir = Path(args.data_dir).expanduser().resolve()
    snapshot: Snapshot
    if args.offline:
        snapshot = offline_snapshot(data_dir, args.project_id)
    else:
        try:
            snapshot = live_snapshot(base)
            if args.project_id and snapshot.project_id and snapshot.project_id != args.project_id:
                raise CanvasError(
                    f"当前画布是 {snapshot.project_id}，不是指定的 {args.project_id}。"
                    "请先在画布页面切换项目。"
                )
        except CanvasError as exc:
            if args.project_id or not args.fallback_offline:
                raise
            print(f"提示：实时画布不可用，改用本地项目快照（{exc}）", file=sys.stderr)
            snapshot = offline_snapshot(data_dir, args.project_id)
    snapshot = filter_snapshot(
        snapshot,
        selected_only=args.selected,
        ids={item.strip() for item in (args.ids or "").split(",") if item.strip()} or None,
        keyword=args.keyword or "",
    )
    nodes = snapshot.nodes
    if not nodes:
        raise CanvasError("筛选后没有可导出的节点。")
    groups = group_map(nodes)
    group_ids = shot_group_ids(nodes, args.all_groups)
    shot_groups = [groups[group_id] for group_id in group_ids if group_id in groups]
    anchor_groups = [
        node for node in nodes
        if node.type == "group" and node.id not in set(group_ids)
    ]
    anchor_nodes: list[Node] = [
        node for node in nodes
        if node.type not in ("group", "text") and not node.group_id
    ]
    for group in anchor_groups:
        anchor_nodes.extend(group_members(nodes, group.id))
    anchors: list[AssetPlan] = []
    for group in anchor_groups:
        hint = infer_role(group.title, "image")
        if hint == "other":
            hint = ""
        anchors.extend(media_plan(group_members(nodes, group.id), role_hint=hint))
    for node in anchor_nodes:
        if any(plan.node.id == node.id for plan in anchors):
            continue
        anchors.extend(media_plan([node]))

    shot_defs: list[tuple[dict[str, Any], list[AssetPlan]]] = []
    if shot_groups:
        for group in shot_groups:
            members = group_members(nodes, group.id)
            shot, plans = build_shot(group, members, duration=args.duration, size=args.size)
            shot_defs.append((shot, plans))
    else:
        shot_nodes = [
            node for node in nodes
            if node.type != "group"
            and (not node.group_id or node.group_id in set(group_ids))
            and node.id not in {plan.node.id for plan in anchors}
        ]
        if not shot_nodes:
            shot_nodes = [node for node in nodes if node.type != "group"]
        shot, plans = build_single_shot(snapshot, shot_nodes, duration=args.duration, size=args.size)
        shot_defs.append((shot, plans))

    for index, (shot, plans) in enumerate(shot_defs, 1):
        shot["id"] = f"shot-{index:02d}"
        if shot_groups:
            shot["title"] = shot.get("title") or f"镜头 {index:02d}"
        else:
            shot["title"] = f"镜头 {index:02d} · {normalize_shot_title(snapshot.title)}"

    all_shot_plans = [plan for _, plans in shot_defs for plan in plans]
    if not anchors and not all_shot_plans and not shot_groups:
        raise CanvasError("画布没有可导出的图片、视频或音频节点。请先生成或插入素材。")
    if len(anchors) + max((len(plans) for _, plans in shot_defs), default=0) > MAX_REFS:
        raise CanvasError(
            f"项目锚点 {len(anchors)} 个 + 单镜参考超过 {MAX_REFS} 个。"
            "请把重复素材移出锚点分组，或把镜头拆细。"
        )

    slug = muse_project.slugify(args.slug or snapshot.title or "muse-project")
    out_dir = (Path(args.out).expanduser() if args.out else muse_project.PROJECTS_DIR / slug).resolve()
    for path in (out_dir, out_dir / "refs", out_dir / "shots"):
        if any(path.resolve().is_relative_to(directory) for directory in {data_dir, DEFAULT_DATA_DIR.resolve()}):
            raise CanvasError("导出目标不能写入画布数据目录。请选择独立的项目包目录。")
    if out_dir.exists() and any(out_dir.iterdir()) and not args.force:
        if (out_dir / "project.json").exists() or (out_dir / "refs").exists():
            raise CanvasError(f"目标目录已存在：{out_dir}。用 --force 覆盖项目文件，或换 --out。")
    refs_dir = out_dir / "refs"
    shots_dir = out_dir / "shots"
    refs_dir.mkdir(parents=True, exist_ok=True)
    shots_dir.mkdir(parents=True, exist_ok=True)
    if args.force:
        for path in refs_dir.glob("*"):
            if path.is_file():
                path.unlink()

    used_names: set[str] = set()
    anchor_refs: list[dict[str, Any]] = []
    order = 1
    for plan in ordered_plans(anchors, []):
        ref = materialize_asset(
            plan, base=base, data_dir=data_dir, refs_dir=refs_dir,
            order=order, used_names=used_names,
        )
        ref["source"]["project_id"] = snapshot.project_id
        anchor_refs.append(ref)
        order += 1

    shots_payload: list[dict[str, Any]] = []
    for shot, plans in shot_defs:
        shot_refs: list[dict[str, Any]] = []
        for plan in ordered_plans([], plans):
            ref = materialize_asset(
                plan, base=base, data_dir=data_dir, refs_dir=refs_dir,
                order=order, used_names=used_names,
            )
            ref["source"]["project_id"] = snapshot.project_id
            shot_refs.append(ref)
            order += 1
        combined = muse_project.refs_for_shot({"anchors": anchor_refs}, {"refs": shot_refs})
        if len(combined) > MAX_REFS:
            raise CanvasError(
                f"{shot.get('title')} 有 {len(combined)} 个参考素材，超过 {MAX_REFS} 个上限。"
            )
        prompt_file = shots_dir / f"{shot['id']}.md"
        markdown = render_shot_markdown(
            shot,
            combined,
            project_title=snapshot.title,
            group_title=next((g.title for g in shot_groups if g.id == shot.get("canvas_group_id")), ""),
        )
        prompt_file.write_text(markdown, encoding="utf-8")
        shot["prompt_file"] = prompt_file.relative_to(out_dir).as_posix()
        shot["refs"] = shot_refs
        shot["prompt_tokens"] = [
            {"token": ref["token"], "file": ref["file"], "role": ref.get("role")}
            for ref in muse_project.token_labels(combined)
        ]
        shots_payload.append(shot)

    manifest = {
        "schema_version": 1,
        "kind": "muse-reference-project",
        "slug": slug,
        "title": snapshot.title,
        "created_at": muse_project.utc_now(),
        "updated_at": muse_project.utc_now(),
        "canvas": {
            "project_id": snapshot.project_id,
            "title": snapshot.title,
            "source": snapshot.source,
            "exported_at": muse_project.utc_now(),
            "client_id": snapshot.client_id,
        },
        "anchors": anchor_refs,
        "shots": shots_payload,
    }
    muse_project.save_manifest(out_dir, manifest)
    (out_dir / "studio-project.json").write_text(
        json.dumps(muse_project.build_studio_export(manifest), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    board_lines = [
        f"# {snapshot.title}",
        "",
        f"- 画布项目：`{snapshot.project_id or '-'}`",
        f"- 数据来源：{snapshot.source}",
        f"- 锚点：{len(anchor_refs)}",
        f"- 镜头：{len(shots_payload)}",
        "",
        "## 镜头",
        "",
    ]
    for index, shot in enumerate(shots_payload, 1):
        board_lines.extend([
            f"### {index:02d}. {shot['title']}",
            "",
            f"- 分组：`{shot.get('canvas_group_id') or '-'}`",
            f"- 规格：{shot['settings']['size']} / {shot['settings']['duration']}s",
            f"- 提示词：`{shot.get('prompt_file')}`",
            "",
        ])
    (out_dir / "board.md").write_text("\n".join(board_lines), encoding="utf-8")

    summary = {
        "project_dir": str(out_dir),
        "project_id": snapshot.project_id,
        "title": snapshot.title,
        "anchors": len(anchor_refs),
        "shots": [
            {
                "id": shot["id"],
                "title": shot["title"],
                "refs": len(shot["refs"]) + len(anchor_refs),
                "prompt_file": shot["prompt_file"],
                "has_prompt": bool(str(shot.get("final_prompt") or "").strip()),
            }
            for shot in shots_payload
        ],
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f"已导出：{out_dir}")
        print(f"项目：{snapshot.title}（{snapshot.project_id or '-'}）")
        print(f"锚点：{len(anchor_refs)} 个；镜头：{len(shots_payload)} 个")
        for shot in summary["shots"]:
            print(
                f"  {shot['id']} {shot['title']} | {shot['refs']} 个参考 | "
                f"{'有提示词' if shot['has_prompt'] else '待补提示词'}"
            )
        print("\n下一步：编辑 shots/*.md 的 MUSE-PROMPT 区块，然后运行")
        print(f"  .venv\\Scripts\\python.exe tools\\muse_studio.py project video {out_dir} --shot 1 --dry-run")
    return 0


def extract_prompt(path: Path) -> str:
    if not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8")
    match = re.search(
        r"<!--\s*MUSE-PROMPT:START\s*-->(.*?)<!--\s*MUSE-PROMPT:END\s*-->",
        text,
        flags=re.DOTALL | re.IGNORECASE,
    )
    return (match.group(1) if match else text).strip()


def probe_media(path: Path) -> dict[str, Any]:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return {}
    try:
        result = subprocess.run(
            [
                ffprobe, "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "stream=width,height,duration",
                "-show_entries", "format=duration",
                "-of", "json",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        data = json.loads(result.stdout or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}
    streams = data.get("streams") if isinstance(data, dict) else []
    stream = streams[0] if streams and isinstance(streams[0], dict) else {}
    fmt = data.get("format") if isinstance(data, dict) else {}
    duration = 0.0
    for value in (stream.get("duration"), (fmt or {}).get("duration")):
        try:
            duration = float(value)
            if duration > 0:
                break
        except (TypeError, ValueError):
            continue
    return {
        "width": int(stream.get("width") or 0),
        "height": int(stream.get("height") or 0),
        "duration": duration,
    }


def guess_mime(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in EXT_MIME:
        return EXT_MIME[suffix]
    guessed, _ = mimetypes.guess_type(path.name)
    return clean_mime(guessed or "") or "application/octet-stream"


def upload_asset(base: str, path: Path, kind: str) -> tuple[str, str, int]:
    collection = "images" if kind == "image" else "media"
    key = f"muse-{uuid.uuid4().hex}"
    mime = guess_mime(path)
    data = path.read_bytes()
    request(
        "PUT",
        f"{base}/api/assets/{collection}/{key}",
        base=base,
        timeout=180,
        headers={
            "Content-Type": mime,
            "X-Canvas-Client-Id": "muse-canvas-bridge",
        },
        data=data,
    )
    return key, mime, len(data)


def push_source(project_dir: Path, manifest: dict[str, Any], shot: dict[str, Any],
                target: Path, kind: str) -> dict[str, Any]:
    refs = [
        *(manifest.get("anchors") or []),
        *(ref for item in manifest.get("shots") or [] for ref in item.get("refs") or []),
        *(entry.get("reference") for entry in manifest.get("quarantined_refs") or []),
        *(shot.get("outputs") or []),
    ]
    sources = []
    for ref in refs:
        if not isinstance(ref, dict):
            continue
        value = ref.get("file") or ref.get("path")
        if not value or (project_dir / value).resolve() != target:
            continue
        source = muse_project.reference_source(ref)
        tool = str(source.get("tool") or "").strip().lower()
        if tool in {"image_gen", "image_gen.imagegen"}:
            raise CanvasError("隔离图片不可推回画布")
        if not source and kind == "video" and ref.get("task_id") and ref.get("status") == "completed":
            source = {"tool": "muse-video", "task_id": ref["task_id"]}
        if source:
            sources.append(source)
    allowed = next((source for source in sources if source.get("tool") ==
                    ("muse-image" if kind == "image" else "muse-video")), None)
    if allowed:
        return allowed
    local = next((source for source in sources if source.get("type") == "local" and not source.get("tool")), None)
    if kind == "image" and local is None:
        raise CanvasError("图片缺少已登记的来源，请先登记为本地镜头参考或使用 Muse 生图登记。")
    return local or {"type": "local"}


def push_result(args: argparse.Namespace) -> int:
    base = canvas_base(args.canvas_base)
    project_dir = muse_project.resolve_project_dir(args.project)
    manifest = muse_project.load_manifest(project_dir)
    shot = muse_project.select_shot(manifest, args.shot)
    target = Path(args.file).expanduser().resolve()
    if not target.is_file():
        raise CanvasError(f"结果文件不存在：{target}")
    kind = args.kind
    if kind == "auto":
        mime = guess_mime(target)
        kind = "image" if mime.startswith("image/") else "video"
    if kind not in ("image", "video"):
        raise CanvasError("只支持把图片或视频推回画布")
    source = push_source(project_dir, manifest, shot, target, kind)
    snapshot = live_snapshot(base)
    canvas_project = str((manifest.get("canvas") or {}).get("project_id") or "")
    if canvas_project and snapshot.project_id and canvas_project != snapshot.project_id:
        if not args.allow_other_project:
            raise CanvasError(
                f"当前画布项目是 {snapshot.project_id}，项目包属于 {canvas_project}。"
                "请切换回原画布，或加 --allow-other-project。"
            )
    key, mime, size = upload_asset(base, target, kind)
    media = probe_media(target)
    width = int(media.get("width") or 0) or (1024 if kind == "image" else 1280)
    height = int(media.get("height") or 0) or (1024 if kind == "image" else 720)
    max_x = max((node.x + node.width for node in snapshot.nodes), default=0)
    x = float(args.x) if args.x is not None else max_x + 80
    y = float(args.y) if args.y is not None else 0
    display_width = 360.0
    display_height = round(display_width * height / max(1, width), 2)
    node_id = f"muse-result-{uuid.uuid4().hex[:12]}"
    title = args.title or f"{shot.get('title') or '镜头'} · 成片"
    metadata: dict[str, Any] = {
        "storageKey": key,
        "mimeType": mime,
        "mediaKind": kind,
        "status": "success",
        "naturalWidth": width,
        "naturalHeight": height,
        "bytes": size,
        "museReferenceSource": source,
    }
    if media.get("duration"):
        metadata["durationMs"] = int(media["duration"] * 1000)
    result = canvas_tool(
        "canvas_apply_ops",
        {
            "ops": [
                {
                    "type": "add_node",
                    "id": node_id,
                    "nodeType": kind,
                    "title": title,
                    "x": x,
                    "y": y,
                    "width": display_width,
                    "height": display_height,
                    "metadata": metadata,
                }
            ]
        },
        base=base,
    )
    output = {
        "task_id": str(source.get("task_id") or ""),
        "source": source,
        "file": str(target),
        "canvas_project_id": snapshot.project_id,
        "canvas_node_id": node_id,
        "storage_key": key,
        "mime": mime,
        "bytes": size,
        "width": width,
        "height": height,
        "created_at": muse_project.utc_now(),
    }
    muse_project.update_shot_output(manifest, shot, output)
    muse_project.save_manifest(project_dir, manifest)
    if args.json:
        print(json.dumps({"ok": True, "result": result, "output": output}, ensure_ascii=False, indent=2))
    else:
        print(f"已推回画布：{node_id}")
        print(f"项目：{snapshot.title}（{snapshot.project_id}）")
        print(f"素材：{key} / {mime} / {size} bytes")
        print(f"尺寸：{width}x{height}")
    return 0


def project_ref_path(project_dir: Path, ref: dict[str, Any]) -> Path | None:
    value = str(ref.get("file") or "").strip()
    if not value:
        return None
    path = (project_dir / value).resolve()
    try:
        path.relative_to(project_dir.resolve())
    except ValueError:
        return None
    return path if path.is_file() else None


def import_project(args: argparse.Namespace) -> int:
    base = canvas_base(args.canvas_base)
    project_dir = muse_project.resolve_project_dir(args.project)
    manifest = muse_project.load_manifest(project_dir)
    muse_project.require_reference_provenance(manifest)
    snapshot = live_snapshot(base)

    canvas_project = str((manifest.get("canvas") or {}).get("project_id") or "")
    if canvas_project and snapshot.project_id and canvas_project != snapshot.project_id:
        if not args.allow_other_project:
            raise CanvasError(
                f"项目包属于画布 {canvas_project}，当前画布是 {snapshot.project_id}。"
                "请切换回原画布，或加 --allow-other-project。"
            )

    shots = [shot for shot in manifest.get("shots") or [] if isinstance(shot, dict)]
    if args.anchors_only:
        shots = []
    anchor_refs = [ref for ref in manifest.get("anchors") or [] if isinstance(ref, dict)]
    if args.anchors_only and not anchor_refs:
        raise CanvasError("项目包里没有锚点素材。先运行 project add-ref --anchor 添加锚点。")
    existing_groups = {
        str(node.title or "")
        for node in snapshot.nodes
        if node.type == "group"
    }
    conflicts = [str(shot.get("title") or "") for shot in shots if str(shot.get("title") or "") in existing_groups]
    if conflicts and not args.anchors_only:
        raise CanvasError(
            "画布已有同名镜头分组：" + "、".join(conflicts) +
            "。请先在画布上删除这些分组，或换一个空画布项目再导入。"
        )

    start_x = float(args.x)
    start_y = float(args.y)
    ops: list[dict[str, Any]] = []
    plan: dict[str, Any] = {"anchors": [], "shots": [], "skipped": []}
    next_anchor_x = start_x

    for ref in anchor_refs:
        kind = str(ref.get("kind") or "")
        if args.no_refs or kind not in ("image", "video"):
            plan["skipped"].append({"file": ref.get("file"), "reason": "只导入图片/视频节点或已禁用参考"})
            continue
        path = project_ref_path(project_dir, ref)
        if not path:
            plan["skipped"].append({"file": ref.get("file"), "reason": "文件不存在"})
            continue
        node_id = f"muse-{kind}-{uuid.uuid4().hex[:10]}"
        width, height = (300.0, 200.0)
        metadata: dict[str, Any] = {}
        if not args.dry_run:
            key, mime, size = upload_asset(base, path, kind)
            media = probe_media(path)
            natural_width = int(media.get("width") or 0) or (1280 if kind == "video" else 1024)
            natural_height = int(media.get("height") or 0) or (720 if kind == "video" else 1024)
            height = round(width * natural_height / max(1, natural_width), 2)
            metadata = {
                "museReferenceSource": muse_project.reference_source(ref),
                "storageKey": key,
                "mimeType": mime,
                "mediaKind": kind,
                "status": "success",
                "naturalWidth": natural_width,
                "naturalHeight": natural_height,
                "bytes": size,
            }
            if media.get("duration"):
                metadata["durationMs"] = int(media["duration"] * 1000)
        ops.append({
            "type": "add_node",
            "id": node_id,
            "nodeType": kind,
            "title": str(ref.get("name") or path.name),
            "x": next_anchor_x,
            "y": start_y,
            "width": width,
            "height": height,
            "metadata": metadata,
        })
        plan["anchors"].append({
            "node_id": node_id,
            "title": str(ref.get("name") or path.name),
            "kind": kind,
            "x": next_anchor_x,
            "y": start_y,
        })
        next_anchor_x += width + 40

    shots_top = start_y + (420 if plan["anchors"] else 0)
    column_width = 980.0
    row_height = 1000.0
    text_width = 540.0
    text_height = 460.0
    asset_width = 260.0
    for index, shot in enumerate(shots):
        column = index % 2
        row = index // 2
        shot_x = start_x + column * column_width
        shot_y = shots_top + row * row_height
        member_ids: list[str] = []
        text_id = f"muse-text-{uuid.uuid4().hex[:10]}"
        prompt_file = str(shot.get("prompt_file") or "").strip()
        prompt = extract_prompt(project_dir / prompt_file) if prompt_file else ""
        prompt = prompt or str(shot.get("final_prompt") or "").strip()
        title = f"{shot.get('title') or shot.get('id') or '镜头'} 提示词"
        ops.append({
            "type": "add_node",
            "id": text_id,
            "nodeType": "text",
            "title": title,
            "x": shot_x + 300,
            "y": shot_y,
            "width": text_width,
            "height": text_height,
            "metadata": {"content": prompt},
        })
        card_id = f"muse-text-{uuid.uuid4().hex[:10]}"
        settings = shot.get("settings") if isinstance(shot.get("settings"), dict) else {}
        card_text = (
            f"规格：{settings.get('size') or '16:9'} / {settings.get('duration') or 10} 秒\n"
            f"要点：{shot.get('notes') or '按提示词执行'}"
        )
        ops.append({
            "type": "add_node",
            "id": card_id,
            "nodeType": "text",
            "title": f"{shot.get('title') or shot.get('id') or '镜头'} 卡片",
            "x": shot_x + 300,
            "y": shot_y + 480,
            "width": text_width,
            "height": 140,
            "metadata": {"content": card_text},
        })
        member_ids.extend([text_id, card_id])
        ref_rows = []
        for ref_index, ref in enumerate(shot.get("refs") or []):
            if not isinstance(ref, dict):
                continue
            kind = str(ref.get("kind") or "")
            if args.no_refs or kind not in ("image", "video"):
                plan["skipped"].append({"file": ref.get("file"), "reason": "只导入图片/视频节点或已禁用参考"})
                continue
            path = project_ref_path(project_dir, ref)
            if not path:
                plan["skipped"].append({"file": ref.get("file"), "reason": "文件不存在"})
                continue
            node_id = f"muse-{kind}-{uuid.uuid4().hex[:10]}"
            asset_height = 146.0
            metadata = {}
            if not args.dry_run:
                key, mime, size = upload_asset(base, path, kind)
                media = probe_media(path)
                natural_width = int(media.get("width") or 0) or (1280 if kind == "video" else 1024)
                natural_height = int(media.get("height") or 0) or (720 if kind == "video" else 1024)
                asset_height = round(asset_width * natural_height / max(1, natural_width), 2)
                metadata = {
                    "museReferenceSource": muse_project.reference_source(ref),
                    "storageKey": key,
                    "mimeType": mime,
                    "mediaKind": kind,
                    "status": "success",
                    "naturalWidth": natural_width,
                    "naturalHeight": natural_height,
                    "bytes": size,
                }
                if media.get("duration"):
                    metadata["durationMs"] = int(media["duration"] * 1000)
            ops.append({
                "type": "add_node",
                "id": node_id,
                "nodeType": kind,
                "title": str(ref.get("name") or path.name),
                "x": shot_x,
                "y": shot_y + ref_index * 230,
                "width": asset_width,
                "height": asset_height,
                "metadata": metadata,
            })
            member_ids.append(node_id)
            ref_rows.append({
                "node_id": node_id,
                "title": str(ref.get("name") or path.name),
                "kind": kind,
                "x": shot_x,
                "y": shot_y + ref_index * 230,
            })
        group_id = f"muse-group-{uuid.uuid4().hex[:10]}"
        ops.append({
            "type": "group_nodes",
            "id": group_id,
            "ids": member_ids,
            "title": str(shot.get("title") or shot.get("id") or "镜头"),
        })
        plan["shots"].append({
            "group_id": group_id,
            "title": str(shot.get("title") or shot.get("id") or "镜头"),
            "text_node_id": text_id,
            "prompt_chars": len(prompt),
            "refs": ref_rows,
        })

    result = None
    if not args.dry_run:
        if not ops:
            raise CanvasError("项目包里没有可导入的节点")
        result = canvas_tool("canvas_apply_ops", {"ops": ops}, base=base, timeout=120)
        manifest["canvas"] = {
            "project_id": snapshot.project_id,
            "title": snapshot.title,
            "source": snapshot.source,
            "exported_at": muse_project.utc_now(),
            "client_id": snapshot.client_id,
        }
        muse_project.save_manifest(project_dir, manifest)

    payload = {
        "ok": True,
        "dry_run": bool(args.dry_run),
        "canvas_project_id": snapshot.project_id,
        "canvas_title": snapshot.title,
        "ops": len(ops),
        "plan": plan,
        "result": result,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"{'预演' if args.dry_run else '已导入'}：{manifest.get('title')} → {snapshot.title}")
        print(f"锚点：{len(plan['anchors'])} 个 | 镜头：{len(plan['shots'])} 个 | ops：{len(ops)}")
        for row in plan["shots"]:
            print(f"  {row['title']} → 分组 {row['group_id']}，提示词 {row['prompt_chars']} 字，参考 {len(row['refs'])} 个")
        if plan["skipped"]:
            print(f"跳过：{len(plan['skipped'])} 个非图片/视频或缺失素材")
        if not args.dry_run:
            print("下一步：打开画布检查分组，再运行 board/export 验证。")
    return 0


def describe_board(args: argparse.Namespace) -> int:
    base = canvas_base(args.canvas_base)
    data_dir = Path(args.data_dir).expanduser().resolve()
    if args.offline:
        snapshot = offline_snapshot(data_dir, args.project_id)
    else:
        try:
            snapshot = live_snapshot(base)
        except CanvasError:
            if not args.fallback_offline:
                raise
            snapshot = offline_snapshot(data_dir, args.project_id)
    groups = group_map(snapshot.nodes)
    rows = []
    for node in sorted(snapshot.nodes, key=lambda item: (item.y, item.x, item.title)):
        media = media_items(node)
        rows.append({
            "id": node.id,
            "type": node.type,
            "title": node.title,
            "group": groups.get(node.group_id).title if node.group_id in groups else "",
            "x": node.x,
            "y": node.y,
            "role": infer_role(node.title, node.type),
            "prompt": node.prompt[:200],
            "content": node.content[:200],
            "media": [
                {
                    "storage_key": item["storage_key"],
                    "mime": item.get("mime"),
                    "bytes": item.get("bytes"),
                }
                for item in media
            ],
        })
    payload = {
        "project_id": snapshot.project_id,
        "title": snapshot.title,
        "source": snapshot.source,
        "selected_ids": snapshot.selected_ids,
        "nodes": rows,
        "connections": snapshot.connections,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"画布：{snapshot.title}（{snapshot.project_id or '-'}）")
        print(f"来源：{snapshot.source}；节点：{len(rows)}")
        if snapshot.selected_ids:
            print(f"选中：{', '.join(snapshot.selected_ids)}")
        for row in rows:
            group = f" @ {row['group']}" if row["group"] else ""
            print(f"  [{row['type']}] {row['title']}{group} | {row['id']}")
            if row["prompt"]:
                print(f"      prompt: {row['prompt'][:100]}")
            if row["content"]:
                print(f"      text: {row['content'][:100]}")
            for item in row["media"]:
                print(f"      media: {item['storage_key']} ({item['mime'] or '?'})")
    return 0


def doctor(args: argparse.Namespace) -> int:
    base = canvas_base(args.canvas_base)
    data_dir = Path(args.data_dir).expanduser().resolve()
    health = canvas_health(base)
    cli_health: dict[str, Any] = {}
    try:
        cli_health = request_json("GET", f"{api_base(args.api_base)}/healthz", base=base, timeout=5)
    except CanvasError as exc:
        cli_health = {"ok": False, "error": str(exc)}
    projects = read_project_files(data_dir)
    payload = {
        "canvas_base": base,
        "canvas_ok": bool(health.get("ok")),
        "canvas_page_open": bool(health.get("hasCanvas")),
        "canvas_clients": health.get("clients"),
        "canvas_projects": len(projects),
        "muse2api_base": api_base(args.api_base),
        "muse2api_ok": bool(cli_health.get("ok") or cli_health.get("status") == "ok"),
        "muse2api": cli_health,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"画布：{'OK' if payload['canvas_ok'] else 'FAIL'}  {base}")
        print(f"画布页面：{'已打开' if payload['canvas_page_open'] else '未打开'}")
        print(f"画布项目文件：{len(projects)} 个（{data_dir}）")
        print(f"MUSE2API：{'OK' if payload['muse2api_ok'] else 'FAIL'}  {api_base(args.api_base)}")
        if not payload["canvas_ok"]:
            print("  → 运行 start.ps1 启动画布。")
        elif not payload["canvas_page_open"]:
            print("  → 打开 http://127.0.0.1:17371，导出/回推需要页面保持打开。")
    return 0 if payload["canvas_ok"] else 1


def delete_nodes(args: argparse.Namespace) -> int:
    base = canvas_base(args.canvas_base)
    snapshot = live_snapshot(base)
    existing = {node.id: node for node in snapshot.nodes}
    ids: list[str] = []
    for raw in args.ids or []:
        ids.extend(part.strip() for part in str(raw).split(",") if part.strip())
    wanted_titles = set(args.title or [])
    if wanted_titles:
        ids.extend(
            node.id for node in snapshot.nodes
            if str(node.title or "") in wanted_titles
        )
    ids = list(dict.fromkeys(ids))
    if not ids:
        raise CanvasError("需要 --ids 或 --title 指定要删除的节点")
    unknown = [node_id for node_id in ids if node_id not in existing]
    if unknown:
        raise CanvasError("画布上不存在这些节点：" + "、".join(unknown))
    rows = [existing[node_id] for node_id in ids]
    if not args.yes:
        if args.json:
            print(json.dumps({
                "dry_run": True,
                "nodes": [{"id": node.id, "type": node.type, "title": node.title} for node in rows],
            }, ensure_ascii=False, indent=2))
        else:
            print("将删除以下节点（加 --yes 才执行）：")
            for node in rows:
                print(f"  [{node.type}] {node.title} | {node.id}")
        return 0
    result = canvas_tool(
        "canvas_apply_ops",
        {"ops": [{"type": "delete_node", "ids": ids}]},
        base=base,
    )
    output = {
        "deleted": [{"id": node.id, "title": node.title} for node in rows],
        "result": result,
    }
    if args.json:
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        print(f"已删除 {len(rows)} 个节点：")
        for node in rows:
            print(f"  {node.title} | {node.id}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="muse_canvas.py",
        description="无限画布 <-> 全能参考工作台项目包桥接",
    )
    parser.add_argument("--canvas-base", default=None, help="画布地址，默认 http://127.0.0.1:17371")
    parser.add_argument("--api-base", default=None, help="MUSE2API 地址，默认 http://127.0.0.1:18610")
    parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR), help="画布数据目录")
    parser.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    sub = parser.add_subparsers(dest="command", required=True)

    def add_output_flags(command: argparse.ArgumentParser) -> None:
        command.add_argument(
            "--json",
            action="store_true",
            default=argparse.SUPPRESS,
            help="输出机器可读 JSON",
        )

    doc = sub.add_parser("doctor", help="检查画布、页面与 MUSE2API")
    add_output_flags(doc)
    doc.set_defaults(handler=doctor)

    board = sub.add_parser("board", help="查看画布节点和分组")
    board.add_argument("--project-id", default=None)
    board.add_argument("--offline", action="store_true", help="直接读取 canvas-data 快照")
    board.add_argument("--fallback-offline", action="store_true", default=True)
    add_output_flags(board)
    board.set_defaults(handler=describe_board)

    export = sub.add_parser("export", help="把画布导出为工作台项目包")
    export.add_argument("--project-id", default=None)
    export.add_argument("--out", default=None, help="输出目录，默认 workbench-data/projects/<slug>")
    export.add_argument("--slug", default=None)
    export.add_argument("--selected", action="store_true", help="只导出当前选区（需实时画布）")
    export.add_argument("--ids", default=None, help="逗号分隔的节点/分组 ID")
    export.add_argument("--keyword", default=None)
    export.add_argument("--all-groups", action="store_true", help="所有分组都当作镜头；默认只认“镜头/分镜/shot”分组")
    export.add_argument("--duration", type=int, choices=[5, 6, 8, 10], default=10)
    export.add_argument("--size", choices=["16:9", "9:16", "1:1", "4:3", "3:4"], default="16:9")
    export.add_argument("--offline", action="store_true", help="不调用实时画布，直接读本地快照")
    export.add_argument(
        "--fallback-offline",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="显式允许在实时画布不可用时读取本地快照",
    )
    export.add_argument("--force", action="store_true", help="覆盖目标项目文件和 refs")
    add_output_flags(export)
    export.set_defaults(handler=export_board)

    push = sub.add_parser("push", help="把生成的视频/图片推回画布")
    push.add_argument("--project", required=True, help="项目目录或 slug")
    push.add_argument("--shot", default="1", help="镜头序号/ID/名称")
    push.add_argument("--file", required=True, help="视频或图片路径")
    push.add_argument("--kind", choices=["auto", "video", "image"], default="auto")
    push.add_argument("--title", default=None)
    push.add_argument("--x", type=float, default=None)
    push.add_argument("--y", type=float, default=None)
    push.add_argument("--allow-other-project", action="store_true")
    add_output_flags(push)
    push.set_defaults(handler=push_result)

    import_cmd = sub.add_parser("import", help="把工作台项目包导入当前画布")
    import_cmd.add_argument("--project", required=True, help="项目目录或 slug")
    import_cmd.add_argument("--x", type=float, default=80.0, help="左上角起点 X")
    import_cmd.add_argument("--y", type=float, default=80.0, help="左上角起点 Y")
    import_cmd.add_argument("--no-refs", action="store_true", help="只导入镜头分组和提示词，不上传参考素材")
    import_cmd.add_argument("--anchors-only", action="store_true", help="只导入项目锚点，不动已有镜头分组")
    import_cmd.add_argument("--allow-other-project", action="store_true")
    import_cmd.add_argument("--dry-run", action="store_true", help="只打印导入计划，不写画布")
    add_output_flags(import_cmd)
    import_cmd.set_defaults(handler=import_project)

    delete_cmd = sub.add_parser("delete", help="删除画布节点（默认只预览）")
    delete_cmd.add_argument("--ids", action="append", default=[], help="节点 ID，可逗号分隔")
    delete_cmd.add_argument("--title", action="append", default=[], help="按标题删除，可重复")
    delete_cmd.add_argument("--yes", action="store_true", help="确认执行删除")
    add_output_flags(delete_cmd)
    delete_cmd.set_defaults(handler=delete_nodes)
    return parser


def main(argv: list[str] | None = None) -> int:
    configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except (CanvasError, muse_project.ProjectError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("已取消", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
