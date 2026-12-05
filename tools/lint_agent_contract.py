"""Check the current agent instruction budget and local documentation links."""
from pathlib import Path
import re
import subprocess
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
ROOT_BUDGET = 242
CURRENT_DOCS = ("README.md", "README.en.md", "AGENT-SETUP.md", "canvas-data/README.md",
                "docs/MUSE-STUDIO.md", "docs/PLAYBOOK.md",
                "docs/tutorials/QmMuseStudio-从零搭建教程-v3.md")
MARKDOWN_LINK = re.compile(r"!?\[[^\]\n]+\]\((<[^>\n]+>|[^)\n]+)\)")
SECTIONS = {
    "README.md": (
        "通过 Agent Harness 一键安装", "首次使用", "策划、生成与验收",
        "相关文档", "开源致谢", "交流与反馈",
    ),
    "README.en.md": (
        "Install with an agent harness", "First run", "Plan, generate, and review",
        "Documentation", "Open-source acknowledgments", "Questions and feedback",
    ),
}
ACKNOWLEDGMENTS = {
    "https://github.com/czg86389-hub/muse2api": "MIT",
    "https://github.com/basketikun/infinite-canvas": "MIT",
    "https://github.com/LuoJiangYong/muse-video-skill": "MIT",
    "https://github.com/masonmosen/muse-video-prompt-skill": "MIT",
    "https://github.com/apimodels/muse-video-prompts": "CC BY 4.0",
}
INSTALL_COMMANDS = (
    "git clone https://github.com/hiwise/QmMuseStudio.git\ncd QmMuseStudio\n"
    "python bootstrap.py --start --json",
    "npx -y @basketikun/infinite-canvas@latest serve --data-dir ./canvas-data --port 17371",
)
UPSTREAM_SECTIONS = re.compile(
    r"cool\s+ai|coolai\.mov|^#{1,6}[^\n]*(?:docker|\bvps\b|api examples?|api 示例|"
    r"environment variables|环境变量)|^\s*(?:curl\s|docker compose\s)",
    re.IGNORECASE | re.MULTILINE,
)


def readme_problems(name: str, source: str) -> list[str]:
    problems = []
    headings = tuple(re.findall(r"^## ([^\n]+)$", source, re.MULTILINE))
    other = "README.en.md" if name == "README.md" else "README.md"
    language_switch = "[English](README.en.md)" if name == "README.md" else "[简体中文](README.md)"
    if headings != SECTIONS[name]:
        problems.append("unexpected section sequence")
    if not any(language_switch in line for line in source.splitlines()[:5]):
        problems.append(f"missing language switch to {other}")
    if tuple(re.findall(r"^```bash\n(.*?)\n```$", source, re.MULTILINE | re.DOTALL)) != INSTALL_COMMANDS:
        problems.append("unexpected installation command blocks")
    rows = re.findall(r"^\| \[[^\]]+\]\((https://github\.com/[^)]+)\) \| [^\n|]+ \| ([^\n|]+) \|$",
                      source, re.MULTILINE)
    if len(rows) != len(ACKNOWLEDGMENTS) or dict(rows) != ACKNOWLEDGMENTS:
        problems.append("unexpected upstream acknowledgments or licenses")
    if "](https://x.com/hiwise_aigc)" not in source:
        problems.append("missing X feedback link")
    if UPSTREAM_SECTIONS.search(source):
        problems.append("upstream promotion or deployment material")
    return [f"{name}: {problem}" for problem in problems]


def main() -> int:
    instruction = ROOT / "AGENTS.md"
    problems = []
    if not instruction.is_file():
        problems.append("AGENTS.md is missing")
    elif len(instruction.read_bytes().replace(b"\r\n", b"\n")) > ROOT_BUDGET:
        problems.append(f"AGENTS.md exceeds the selected {ROOT_BUDGET}-byte budget")
    for skill in sorted((ROOT / ".agents" / "skills").rglob("SKILL.md")):
        problems.append(f"unexpected project skill: {skill.relative_to(ROOT)}")

    tracked = set(subprocess.check_output(
        ["git", "ls-files", "-z"], cwd=ROOT, encoding="utf-8"
    ).split("\0"))
    for name in CURRENT_DOCS:
        doc = ROOT / name
        if not doc.is_file():
            problems.append(f"{name}: missing document")
            continue
        source = doc.read_text(encoding="utf-8")
        if name in SECTIONS:
            problems.extend(readme_problems(name, source))
        for match in MARKDOWN_LINK.finditer(source):
            href = urlsplit(match[1].strip("<>"))
            if href.scheme or href.netloc or not href.path:
                continue
            target = (doc.parent / unquote(href.path)).resolve()
            if not target.is_relative_to(ROOT):
                problems.append(f"{name}: link leaves checkout: {match[1]}")
                continue
            relative = target.relative_to(ROOT).as_posix()
            if relative not in tracked and not any(path.startswith(relative + "/") for path in tracked):
                problems.append(f"{name}: missing tracked target: {match[1]}")
    if problems:
        print("\n".join(problems))
        return 1
    print("Bilingual README and current documentation links OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
