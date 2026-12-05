"""Inventory committed documents and classify claim spans against the audited baseline."""
import argparse
import csv
import hashlib
from pathlib import Path
import re
import subprocess

from run import PROTOCOL

ROOT = Path(__file__).resolve().parents[1]
SUFFIXES = {".md", ".mdx", ".mdc", ".rules", ".rst", ".adoc", ".org", ".txt"}
RESTATE = "restates_code_or_types"
ENFORCE = "mechanically_enforceable"
JUDGMENT = "irreducible_judgment"
ADVISORY = {"AGENTS.md", "AGENT-SETUP.md", "GENERATION_QUEUE.md", "VERSION_REPORTING.md",
            "docs/MUSE-STUDIO.md", "docs/PLAYBOOK.md"}
SIGNALS = {
    ENFORCE: re.compile(r"必须|禁止|不允许|校验|验证|上限|门禁|阈值|约束|限制|不重试|幂等|"
                        r"\b(must|forbid|limit|validate|reject|never|required|timeout|schema|exit code)\b", re.I),
    RESTATE: re.compile(r"python|ffmpeg|ffprobe|curl|npm|cli|http|/v1/|localhost|api|"
                        r"字段|脚本|参数|用法|安装器|路径|选项|端口|目录|输出|读写|config", re.I),
    JUDGMENT: re.compile(r"观感|色彩|构图|节奏|动机|时机|场面|镜头语言|笑点|情绪|叙事|美学|"
                         r"\b(pacing|style|storytelling|creative|tone|motivation)\b", re.I),
}


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def scope(path):
    name = Path(path).name
    suffix = Path(path).suffix.lower()
    if name in {"LICENSE", "THIRD_PARTY_NOTICES.md", "ORIGIN.md"}:
        return "attribution"
    if ".cursor/" in path or name in {".cursorrules", "CLAUDE.md", "AGENTS", "AGENTS.md"}:
        return "agent"
    if "/workflows/" in path:
        return "workflow"
    if "/assets/schemas/" in path:
        return "schema"
    if "/metadata/" in path and suffix in {".yaml", ".yml", ".json"}:
        return "structured_rule"
    if ("/cases/" in path and name == "INDEX.md") or name == "CHANGELOG.md":
        return "derived_or_historical"
    if "/assets/templates/" in path:
        return "template"
    if "/assets/examples/" in path or "/docs/preview/" in path:
        return "example_artifact"
    if name == "requirements.txt" or suffix in {".json", ".yaml", ".yml", ".toml"}:
        return "configuration_or_data"
    if suffix in SUFFIXES:
        if name == "SKILL.md":
            return "skill_entry"
        if "/cases/" in path:
            return "case_reference"
        if path.startswith(".agents/skills/") or path in ADVISORY:
            return "agent"
        return "human_or_vendor"
    if suffix in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp4", ".xlsx", ".mov", ".zip"}:
        return "binary_asset"
    return "implementation_or_asset"


def classify(path, category, heading, text, fenced):
    if category in {"template", "structured_dependencies"}:
        return ENFORCE, "render template or dependency input"
    if category == "attribution":
        return JUDGMENT, "attribution, scope or source description"
    if "/cases/" in path and Path(path).name not in {"INDEX.md", "_TEMPLATE.md"}:
        return JUDGMENT, "creative case evidence and interpretation"
    if "/assets/examples/" in path or category == "example_artifact":
        return JUDGMENT, "worked example"
    if path in {"GENERATION_QUEUE.md", "VERSION_REPORTING.md"}:
        return ENFORCE, "behaviors covered by queue and version regression suites"
    if path == "AGENTS.md":
        if any(word in text for word in ("anchors[].source", "页面必须", "超时只按")):
            return ENFORCE, "tools/muse_project.py, tools/muse_canvas.py, tools/muse_studio.py"
        return JUDGMENT, "authority, actual media source or guarantees beyond the repository"
    if fenced:
        return RESTATE, "command or implementation sample"
    if SIGNALS[ENFORCE].search(text):
        return ENFORCE, "stated constraint; enforce in the project when it owns the boundary"
    if (fenced or SIGNALS[RESTATE].search(text)) and not SIGNALS[JUDGMENT].search(text):
        return RESTATE, "command, schema, address or implementation summary"
    if SIGNALS[ENFORCE].search(heading) and not SIGNALS[JUDGMENT].search(text):
        return ENFORCE, "part of a verification or contract section"
    return JUDGMENT, "creative, historical, editorial or human-operated choice"


def claims(source):
    """Emit source-line spans, keeping paragraphs, code samples and table rows addressable."""
    heading = ""
    fenced = None
    rows = []
    def flush():
        if rows:
            result = (rows[0][0], rows[-1][0], heading, "\n".join(line for _, line in rows), bool(fenced))
            rows.clear()
            return result
    for number, line in enumerate(source.splitlines(), 1):
        stripped = line.strip()
        fence = re.match(r"^\s*(" + chr(96) + r"{3,}|~{3,})", line)
        if fence:
            if not fenced:
                if block := flush():
                    yield block
                fenced = fence[1][0]
            elif fenced == fence[1][0]:
                if block := flush():
                    yield block
                fenced = None
            continue
        if fenced:
            if stripped:
                rows.append((number, line))
            continue
        if not stripped or re.fullmatch(r"[-=|: ]+", stripped):
            if block := flush():
                yield block
            continue
        if re.match(r"^#{1,6}\s", stripped):
            if block := flush():
                yield block
            heading = stripped.lstrip("# ").strip()
            continue
        if re.match(r"^(\||[-*+]\s|\d+[.)]\s)", stripped):
            if block := flush():
                yield block
        rows.append((number, line))
    if block := flush():
        yield block


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "evaluation")
    parser.add_argument("--ref", default=PROTOCOL["baseline"], help="Git ref or 'worktree'")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    worktree = args.ref == "worktree"
    source_ref = "worktree" if worktree else git("rev-parse", args.ref).decode().strip()
    if worktree:
        names = git("ls-files", "-z", "--cached", "--others", "--exclude-standard")
        records = [(path, None) for path in sorted(set(names.decode().split("\0")))
                   if path and (ROOT / path).is_file()
                   and path not in {"evaluation/inventory.tsv", "evaluation/claims.tsv"}]
    else:
        records = []
        for record in filter(None, git("ls-tree", "-rz", "-l", source_ref).decode().split("\0")):
            metadata, path = record.split("\t", 1)
            mode, kind, digest, size = metadata.split()
            if kind == "blob":
                records.append((path, int(size)))
    files = []
    spans = []
    for path, size in records:
        category = scope(path)
        prose = category not in {"attribution", "derived_or_historical", "configuration_or_data",
                                 "workflow", "schema", "structured_rule", "binary_asset",
                                 "implementation_or_asset"} and (
            Path(path).suffix.lower() in SUFFIXES or category == "agent")
        raw = (ROOT / path).read_bytes() if worktree else None
        files.append((path, len(raw) if worktree else size, category,
                      "claim_spans" if prose else "inventory_only", source_ref))
        if not prose:
            continue
        if raw is None:
            raw = git("show", f"{source_ref}:{path}")
        source = raw.decode("utf-8-sig", errors="replace")
        for start, end, heading, body, fenced in claims(source):
            action, rationale = classify(path, category, heading, body, fenced)
            digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
            spans.append((path, start, end, action, rationale, digest))
    for name, headers, rows in (
        ("inventory.tsv", ("path", "bytes", "scope", "disposition", "source"), files),
        ("claims.tsv", ("path", "first_line", "last_line", "classification", "rationale",
                        "span_sha256"), spans),
    ):
        with (args.out / name).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
            writer.writerow(headers)
            writer.writerows(rows)
    print(f"{len(files)} files, {sum(row[1] for row in files):,} bytes, {len(spans):,} claim spans")


if __name__ == "__main__":
    main()
