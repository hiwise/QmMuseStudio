#!/usr/bin/env python3
"""Shared project-package helpers for the Muse canvas and reference studio.

The package on disk is the handoff contract between the infinite canvas, the
Codex skills and the local MUSE2API gateway. It contains only relative paths so
the whole directory can be moved or backed up without rewriting metadata.
"""

from __future__ import annotations

import json
import mimetypes
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
PROJECTS_DIR = ROOT / "workbench-data" / "projects"

ROLE_PRIORITY = {
    "first": 0,
    "character": 1,
    "scene": 2,
    "style": 3,
    "script": 4,
    "other": 5,
    "motion": 6,
    "audio": 7,
}

ROLE_TOKEN = {
    "image": "图",
    "video": "视频",
    "audio": "音频",
    "document": "文档",
}


class ProjectError(RuntimeError):
    """A user-facing project-package error."""


MUSE_IMAGE_TOOL = "muse-image"


def image_anchor(ref: dict[str, Any]) -> bool:
    mime = str(ref.get("mime") or mimetypes.guess_type(str(ref.get("file") or ""))[0] or "")
    return ref.get("kind") == "image" or mime.startswith("image/")


def reference_source(ref: dict[str, Any]) -> dict[str, Any]:
    source = ref.get("source")
    return source if isinstance(source, dict) else {}


def provenance_issues(manifest: dict[str, Any]) -> list[tuple[list, dict, str]]:
    active = [(manifest.get("anchors") or [], True)]
    active.extend((shot.get("refs") or [], False) for shot in manifest.get("shots") or [])
    rejected = []
    for refs, anchor in active:
        for ref in refs:
            if not isinstance(ref, dict):
                continue
            tool = str(reference_source(ref).get("tool") or "").strip().lower()
            if tool in {"image_gen", "image_gen.imagegen"}:
                rejected.append((refs, ref, tool))
            elif anchor and image_anchor(ref) and reference_source(ref).get("tool") != MUSE_IMAGE_TOOL:
                rejected.append((refs, ref, f"来源必须是 {MUSE_IMAGE_TOOL}（当前：{tool or '未登记'}）"))
    return rejected


def require_reference_provenance(manifest: dict[str, Any]) -> None:
    rejected = provenance_issues(manifest)
    if rejected:
        detail = "、".join(f"{ref.get('file') or '(无文件名)'}: {reason}" for _, ref, reason in rejected)
        raise ProjectError(f"参考来源校验失败：{detail}。运行 project quarantine 隔离后再预检。")


def quarantine_references(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    issues = provenance_issues(manifest)
    quarantined = []
    for refs, ref, reason in issues:
        refs.remove(ref)
        quarantined.append({"reference": ref, "reason": reason})
    if quarantined:
        manifest.setdefault("quarantined_refs", []).extend(quarantined)
    return quarantined


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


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


def slugify(value: str, fallback: str = "muse-project") -> str:
    text = re.sub(r"[^\w\u3400-\u9fff-]+", "-", (value or "").strip(), flags=re.UNICODE)
    text = re.sub(r"-{2,}", "-", text).strip("-_.")
    return (text[:60].strip("-_.") or fallback)


def safe_filename(value: str, fallback: str = "reference", limit: int = 48) -> str:
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", (value or "").strip())
    text = re.sub(r"\s+", "-", text)
    text = re.sub(r"-{2,}", "-", text).strip("-_ .")
    return (text[:limit].strip("-_ .") or fallback)


def unique_path(directory: Path, stem: str, suffix: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    candidate = directory / f"{stem}{suffix}"
    counter = 2
    while candidate.exists():
        candidate = directory / f"{stem}-{counter}{suffix}"
        counter += 1
    return candidate


def resolve_project_dir(value: str | os.PathLike[str] | None) -> Path:
    if value is None or str(value).strip() == "":
        raise ProjectError("需要项目目录或 slug")
    path = Path(value).expanduser()
    if path.is_dir():
        return path.resolve()
    slug_path = PROJECTS_DIR / str(value)
    if slug_path.is_dir():
        return slug_path.resolve()
    raise ProjectError(f"项目目录不存在：{value}")


def manifest_path(project_dir: Path) -> Path:
    return project_dir / "project.json"


def load_manifest(project_dir: Path) -> dict[str, Any]:
    path = manifest_path(project_dir)
    if not path.is_file():
        raise ProjectError(f"缺少项目清单：{path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ProjectError(f"无法读取项目清单：{exc}") from exc
    if not isinstance(data, dict):
        raise ProjectError("项目清单必须是 JSON 对象")
    shots = data.get("shots")
    if not isinstance(shots, list) or not shots:
        raise ProjectError("项目清单里没有 shots")
    return data


def save_manifest(project_dir: Path, manifest: dict[str, Any]) -> Path:
    manifest["updated_at"] = utc_now()
    path = manifest_path(project_dir)
    write_json_atomic(path, manifest)
    return path


def list_projects() -> list[dict[str, Any]]:
    if not PROJECTS_DIR.is_dir():
        return []
    rows: list[dict[str, Any]] = []
    for path in PROJECTS_DIR.iterdir():
        if not path.is_dir():
            continue
        try:
            data = load_manifest(path)
        except ProjectError:
            continue
        rows.append({
            "dir": str(path.resolve()),
            "slug": data.get("slug") or path.name,
            "title": data.get("title") or path.name,
            "shots": len(data.get("shots") or []),
            "updated_at": data.get("updated_at") or "",
            "canvas_project_id": (data.get("canvas") or {}).get("project_id") or "",
        })
    return sorted(rows, key=lambda item: item.get("updated_at") or "", reverse=True)


def shot_index(manifest: dict[str, Any], shot: dict[str, Any]) -> int:
    shots = manifest.get("shots") or []
    for index, item in enumerate(shots):
        if item is shot or item.get("id") == shot.get("id"):
            return index
    return 0


def select_shot(manifest: dict[str, Any], selector: str | int | None) -> dict[str, Any]:
    shots = manifest.get("shots") or []
    if not shots:
        raise ProjectError("项目没有镜头")
    if selector is None or str(selector).strip() == "":
        return shots[0]
    text = str(selector).strip()
    if text.isdigit():
        index = int(text) - 1
        if 0 <= index < len(shots):
            return shots[index]
        raise ProjectError(f"镜头序号超出范围：{text}（共 {len(shots)} 个）")
    for shot in shots:
        if shot.get("id") == text:
            return shot
    matches = [shot for shot in shots if text.lower() in str(shot.get("title") or "").lower()]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise ProjectError(f"找不到镜头：{selector}")
    names = "、".join(str(shot.get("title") or shot.get("id")) for shot in matches)
    raise ProjectError(f"镜头名称不唯一：{names}")


def refs_for_shot(manifest: dict[str, Any], shot: dict[str, Any]) -> list[dict[str, Any]]:
    anchors = [ref for ref in manifest.get("anchors") or [] if isinstance(ref, dict)]
    local = [ref for ref in shot.get("refs") or [] if isinstance(ref, dict)]
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for ref in [*anchors, *local]:
        key = str(ref.get("id") or ref.get("file") or "")
        if not key or key in seen:
            continue
        seen.add(key)
        rows.append(ref)
    return order_refs(rows)


def order_refs(refs: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = [ref for ref in refs if isinstance(ref, dict) and ref.get("file")]

    def key(ref: dict[str, Any]) -> tuple[int, int, str]:
        role = str(ref.get("role") or "other")
        return (
            ROLE_PRIORITY.get(role, ROLE_PRIORITY["other"]),
            int(ref.get("order") or 0),
            str(ref.get("file") or ""),
        )

    return sorted(rows, key=key)


def token_labels(refs: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    counts = {"image": 0, "video": 0, "audio": 0, "document": 0}
    rows: list[dict[str, Any]] = []
    for ref in refs:
        kind = str(ref.get("kind") or "other")
        if kind not in counts:
            rows.append({**ref, "token": "附件"})
            continue
        counts[kind] += 1
        rows.append({**ref, "token": f"{ROLE_TOKEN[kind]}{counts[kind]}"})
    return rows


def ref_path(project_dir: Path, ref: dict[str, Any]) -> Path:
    raw = str(ref.get("file") or "").strip()
    if not raw:
        raise ProjectError("参考素材缺少 file 字段")
    path = (project_dir / raw).resolve()
    try:
        path.relative_to(project_dir.resolve())
    except ValueError as exc:
        raise ProjectError(f"参考素材路径越出了项目目录：{raw}") from exc
    if not path.is_file():
        raise ProjectError(f"参考素材不存在：{path}")
    return path


def update_shot_output(
    manifest: dict[str, Any],
    shot: dict[str, Any],
    output: dict[str, Any],
) -> None:
    outputs = shot.setdefault("outputs", [])
    if not isinstance(outputs, list):
        outputs = []
        shot["outputs"] = outputs
    task_id = str(output.get("task_id") or "")
    if task_id:
        outputs[:] = [item for item in outputs if item.get("task_id") != task_id]
    outputs.insert(0, output)
    shot["last_task_id"] = task_id or shot.get("last_task_id")


def project_summary(manifest: dict[str, Any]) -> str:
    anchors = manifest.get("anchors") or []
    shots = manifest.get("shots") or []
    lines = [
        f"项目：{manifest.get('title') or '未命名'}",
        f"slug：{manifest.get('slug') or '-'}",
        f"画布：{(manifest.get('canvas') or {}).get('project_id') or '-'}",
        f"锚点：{len(anchors)} 个",
        f"镜头：{len(shots)} 个",
    ]
    for index, shot in enumerate(shots, 1):
        refs = refs_for_shot(manifest, shot)
        settings = shot.get("settings") or {}
        prompt = str(shot.get("final_prompt") or "").strip()
        lines.append(
            f"  {index:02d}. {shot.get('title') or shot.get('id')} | "
            f"{settings.get('size') or '16:9'} / {settings.get('duration') or 10}s | "
            f"{len(refs)} 个参考 | 提示词 {len(prompt)} 字"
        )
    return "\n".join(lines)


def build_studio_export(manifest: dict[str, Any]) -> dict[str, Any]:
    """Build a JSON object the browser studio can import (structure only)."""
    shots = []
    for shot in manifest.get("shots") or []:
        fields = shot.get("fields") if isinstance(shot.get("fields"), dict) else {}
        shots.append({
            "title": shot.get("title") or shot.get("id") or "镜头",
            "fields": {
                "subject": fields.get("subject", ""),
                "action": fields.get("action", ""),
                "camera": fields.get("camera", ""),
                "light": fields.get("light", ""),
                "style": fields.get("style", ""),
                "audio": fields.get("audio", ""),
                "negative": fields.get("negative", ""),
            },
            "settings": {
                "duration": int((shot.get("settings") or {}).get("duration") or 10),
                "size": (shot.get("settings") or {}).get("size") or "16:9",
            },
            "locks": {
                "character": True,
                "style": True,
                "motion": False,
                "audio": False,
            },
            "promptMode": "manual" if shot.get("final_prompt") else "auto",
            "finalPrompt": shot.get("final_prompt") or "",
        })
    refs = []
    for ref in [*(manifest.get("anchors") or [])]:
        refs.append({**ref, "shotId": None})
    for shot in manifest.get("shots") or []:
        for ref in shot.get("refs") or []:
            refs.append({**ref, "shotId": shot.get("id")})
    return {
        "schemaVersion": 1,
        "exportedAt": utc_now(),
        "project": {
            "title": manifest.get("title") or "未命名项目",
            "shots": shots,
        },
        "refs": refs,
        "jobs": [],
    }
