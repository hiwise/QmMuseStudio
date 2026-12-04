#!/usr/bin/env python3
"""一键安装器：让 QmMuseStudio 在任意机器上从 clone 到可用。

用法：
    python bootstrap.py            # 安装 + 自检
    python bootstrap.py --check    # 只自检，不改任何文件
    python bootstrap.py --start    # 安装后启动服务
    python bootstrap.py --json     # 机器可读输出（给 agent 用）

退出码：
    0  全部就绪（可调用 CLI）
    1  缺少人工步骤（账号/画布页面），其余已就绪
    2  安装失败或环境不满足

本脚本只做本地文件与服务操作，不调用任何 Muse 生图/生视频接口。
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import secrets
import shutil
import subprocess
import sys
import time
from contextlib import nullcontext, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV_DIR = ROOT / ".venv"
ENV_FILE = ROOT / ".env"
ENV_EXAMPLE = ROOT / ".env.example"
REQUIREMENTS = ROOT / "requirements.txt"
SKILL_REQUIREMENTS = ROOT / ".agents" / "skills" / "muse-video-preproduction" / "requirements.txt"

DEFAULT_API_PORT = 18610
DEFAULT_CANVAS_PORT = 17371

IS_WINDOWS = platform.system() == "Windows"


def _force_utf8_output() -> None:
    """Windows 控制台默认 cp936，中文会变乱码；harness 读 stdout 更需要稳定编码。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass


class BootstrapError(RuntimeError):
    """安装过程中的可预期错误。"""


def venv_python() -> Path:
    if IS_WINDOWS:
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def log(message: str) -> None:
    print(message, flush=True)


def warn(message: str) -> None:
    print(f"警告：{message}", file=sys.stderr, flush=True)


# ------------------------- 环境探测 -------------------------


def detect_python() -> tuple[str, tuple[int, int]]:
    version = sys.version_info[:2]
    if version < (3, 10):
        raise BootstrapError(
            f"需要 Python 3.10 或更高版本，当前是 {version[0]}.{version[1]}。"
            "请升级 Python 后重试。"
        )
    return sys.executable, version


def detect_chromium() -> str | None:
    """返回可用的 Chrome/Chromium/Edge 路径；找不到返回 None。"""
    configured = os.environ.get("MUSE2API_CHROMIUM", "").strip()
    if configured and (Path(configured).is_file() or shutil.which(configured)):
        return configured
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/snap/bin/chromium",
        "/usr/bin/google-chrome",
        "/usr/bin/google-chrome-stable",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    for candidate in candidates:
        if Path(candidate).is_file():
            return candidate
    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "chrome", "msedge"):
        found = shutil.which(name)
        if found:
            return found
    return None


def detect_binary(name: str) -> str | None:
    return shutil.which(name)


def port_open(port: int, host: str = "127.0.0.1") -> bool:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


# ------------------------- 安装步骤 -------------------------


def ensure_venv(python_exe: str) -> Path:
    target = venv_python()
    if target.is_file():
        log(f"[venv] 已存在：{target}")
        return target
    log(f"[venv] 创建虚拟环境：{VENV_DIR}")
    result = subprocess.run(
        [python_exe, "-m", "venv", str(VENV_DIR)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0 or not target.is_file():
        raise BootstrapError(f"创建虚拟环境失败：{result.stderr.strip() or result.stdout.strip()}")
    return target


def install_requirements(python: Path) -> None:
    targets = [REQUIREMENTS]
    if SKILL_REQUIREMENTS.is_file():
        targets.append(SKILL_REQUIREMENTS)
    for req in targets:
        if not req.is_file():
            continue
        rel = req.relative_to(ROOT)
        log(f"[pip] 安装依赖：{rel}")
        result = subprocess.run(
            [str(python), "-m", "pip", "install", "--disable-pip-version-check", "-r", str(req)],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise BootstrapError(
                f"安装 {rel} 失败：\n{result.stderr.strip() or result.stdout.strip()}"
            )


def read_env() -> dict[str, str]:
    values: dict[str, str] = {}
    if not ENV_FILE.is_file():
        return values
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip().strip("'\"")
    return values


# .env.example 里的占位符；照抄进 .env 会让网关用一个公开的假 key 启动。
PLACEHOLDER_KEYS = {
    "m2a_your_secret_admin_key_here",
    "your_key_here",
    "changeme",
}


def _key_is_usable(key: str) -> bool:
    if not key:
        return False
    if key.strip().lower() in PLACEHOLDER_KEYS:
        return False
    # 模板占位符通常明显短于真实 key（真实为 m2a_ + 48 位十六进制 = 52 字符）。
    if not key.startswith("m2a_") or len(key) < 40:
        return False
    return True


def ensure_env(chromium: str | None) -> dict[str, str]:
    """确保 .env 存在且 MUSE2API_KEY 非空。返回最终配置。"""
    if not ENV_FILE.is_file():
        if not ENV_EXAMPLE.is_file():
            raise BootstrapError("缺少 .env.example，无法生成 .env")
        log("[env] 从 .env.example 生成 .env")
        ENV_FILE.write_text(ENV_EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")

    values = read_env()
    if not _key_is_usable(values.get("MUSE2API_KEY", "")):
        new_key = "m2a_" + secrets.token_hex(24)
        if values.get("MUSE2API_KEY"):
            log("[env] 检测到占位符或过短的 MUSE2API_KEY，已替换为随机密钥")
        else:
            log("[env] 生成 MUSE2API_KEY")
        text = ENV_FILE.read_text(encoding="utf-8")
        if re.search(r"^\s*MUSE2API_KEY\s*=", text, flags=re.MULTILINE):
            text = re.sub(
                r"^\s*MUSE2API_KEY\s*=.*$",
                f"MUSE2API_KEY={new_key}",
                text,
                count=1,
                flags=re.MULTILINE,
            )
        else:
            text = text.rstrip("\n") + f"\nMUSE2API_KEY={new_key}\n"
        ENV_FILE.write_text(text, encoding="utf-8")
        values = read_env()

    # 本机绝对路径改写为相对仓库根，避免换机失效。
    updates: dict[str, str] = {}
    home_dir = values.get("MUSE2API_HOME_DIR", "")
    if home_dir and Path(home_dir).is_absolute():
        updates["MUSE2API_HOME_DIR"] = str(ROOT / "data")
    profile_root = values.get("MUSE2API_PROFILE_ROOT", "")
    if profile_root and Path(profile_root).is_absolute():
        updates["MUSE2API_PROFILE_ROOT"] = str(ROOT / "data" / "profiles")
    configured_chromium = values.get("MUSE2API_CHROMIUM", "")
    if configured_chromium and not Path(configured_chromium).is_file() and chromium:
        updates["MUSE2API_CHROMIUM"] = chromium
    elif not configured_chromium and chromium:
        updates["MUSE2API_CHROMIUM"] = chromium

    if updates:
        log(f"[env] 修正本机路径：{', '.join(sorted(updates))}")
        text = ENV_FILE.read_text(encoding="utf-8")
        for key, value in updates.items():
            if re.search(rf"^\s*{re.escape(key)}\s*=", text, flags=re.MULTILINE):
                text = re.sub(
                    rf"^\s*{re.escape(key)}\s*=.*$",
                    # value 可能是 Windows 路径（含反斜杠），必须用 lambda 避免
                    # 被 re 当成转义序列（\P 之类会直接抛 re.error）。
                    lambda _match, k=key, v=value: f"{k}={v}",
                    text,
                    count=1,
                    flags=re.MULTILINE,
                )
            else:
                text = text.rstrip("\n") + f"\n{key}={value}\n"
        ENV_FILE.write_text(text, encoding="utf-8")
        values = read_env()

    return values


def ensure_dirs() -> None:
    for rel in ("data/media", "data/downloads", "data/profiles", "workbench-data/tasks",
                "workbench-data/outputs", "workbench-data/projects", "canvas-data/logs"):
        (ROOT / rel).mkdir(parents=True, exist_ok=True)


# ------------------------- 自检 -------------------------


def http_get(url: str, headers: dict[str, str] | None = None, timeout: float = 5.0) -> dict | None:
    import urllib.error
    import urllib.request

    request = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError, TimeoutError):
        return None
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        return None


def run_doctor(python: Path) -> tuple[int, dict | None]:
    result = subprocess.run(
        [str(python), str(ROOT / "tools" / "muse_studio.py"), "doctor", "--json"],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    payload = None
    if result.stdout.strip():
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError:
            payload = None
    return result.returncode, payload


def build_report(env: dict[str, str], chromium: str | None, started: bool) -> dict:
    api_port = int(env.get("MUSE2API_PORT") or DEFAULT_API_PORT)
    canvas_port = DEFAULT_CANVAS_PORT
    key = env.get("MUSE2API_KEY", "")
    # 只报告「是否配置」，不打印 key 的任何片段，避免进入日志或 CI 输出。
    masked = f"已配置（{len(key)} 字符）" if key else "未配置"

    report: dict = {
        "root": str(ROOT),
        "platform": f"{platform.system()} {platform.release()}",
        "python": f"{sys.version_info[0]}.{sys.version_info[1]}.{sys.version_info[2]}",
        "venv_ready": venv_python().is_file(),
        "env_ready": ENV_FILE.is_file() and bool(key),
        "api_key": masked,
        "chromium": chromium,
        "ffmpeg": detect_binary("ffmpeg"),
        "ffprobe": detect_binary("ffprobe"),
        "node": detect_binary("node"),
        "npx": detect_binary("npx") or detect_binary("npx.cmd"),
        "api_url": f"http://127.0.0.1:{api_port}",
        "canvas_url": f"http://127.0.0.1:{canvas_port}",
        "api_listening": port_open(api_port),
        "canvas_listening": port_open(canvas_port),
        "services_started_by_bootstrap": started,
        # 安装器只负责「本仓库是否可用」。本机可能已有别的 muse2api 在跑，
        # 那不代表这个仓库的 .env / 账号已经配好，所以要单独判断。
        "repo_env_ready": ENV_FILE.is_file() and bool(key),
        "repo_venv_ready": venv_python().is_file(),
        "skills": sorted(
            p.name for p in (ROOT / ".agents" / "skills").iterdir() if (p / "SKILL.md").is_file()
        ) if (ROOT / ".agents" / "skills").is_dir() else [],
        "blockers": [],
        "manual_steps": [],
    }

    if not chromium:
        report["blockers"].append("未找到 Chrome/Chromium/Edge；muse2api 需要它驱动 muse.ai 网页")
    if not report["repo_venv_ready"]:
        report["manual_steps"].append("本仓库虚拟环境缺失：运行 `python bootstrap.py` 完成安装")
    if not report["repo_env_ready"]:
        report["manual_steps"].append(
            "本仓库 .env 或 MUSE2API_KEY 缺失：运行 `python bootstrap.py` 生成"
        )
    if not report["ffprobe"] or not report["ffmpeg"]:
        report["manual_steps"].append(
            "缺少 ffmpeg/ffprobe：抽帧验收与长片拼接不可用，画布节点尺寸会退化为猜测值"
        )
    if not report["node"] or not report["npx"]:
        report["manual_steps"].append("缺少 Node/npx：无限画布无法启动（仅影响画布，不影响 muse2api）")

    if report["api_listening"] and not report["repo_env_ready"]:
        report["manual_steps"].append(
            "检测到 18610 端口有服务在跑，但它不属于本仓库（缺少本仓库 .env）。"
            "请先运行 `python bootstrap.py --start`，或确认 MUSE2API_BASE_URL 指向正确实例"
        )
    elif report["api_listening"]:
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        ready = http_get(f"{report['api_url']}/readyz", headers=headers)
        if ready is None:
            report["manual_steps"].append(
                "已检测到端口监听，但 /readyz 无法读取，请检查 canvas-data/logs/muse2api.err.log"
            )
        else:
            report["readyz"] = ready
            if ready.get("status") != "ready":
                report["manual_steps"].append(
                    "muse2api 已启动但没有可用 muse.ai 账号："
                    "请在浏览器登录 https://muse.ai/ 后导入 Cookie（见 README「账号导入」）"
                )
    else:
        report["manual_steps"].append(
            "muse2api 未启动：运行 `python bootstrap.py --start`，"
            f"或手动执行 `{venv_python()} -m uvicorn app:app --host 127.0.0.1 --port {api_port}`"
        )

    if report["canvas_listening"]:
        report["manual_steps"].append(
            "画布服务已启动：必须在浏览器打开画布页面并保持开启，export/push/import 才能工作"
        )

    return report


def print_report(report: dict) -> None:
    log("")
    log("=== 安装结果 ===")
    log(f"仓库根      : {report['root']}")
    log(f"平台        : {report['platform']}  Python {report['python']}")
    log(f"虚拟环境    : {'就绪' if report['venv_ready'] else '缺失'}")
    log(f".env        : {'就绪' if report['env_ready'] else '缺失'}  (Key {report['api_key']})")
    log(f"浏览器      : {report['chromium'] or '未找到'}")
    log(f"ffmpeg      : {report['ffmpeg'] or '未找到'}")
    log(f"node/npx    : {report['node'] or '未找到'} / {report['npx'] or '未找到'}")
    log(f"muse2api    : {report['api_url']}  {'运行中' if report['api_listening'] else '未启动'}")
    log(f"画布        : {report['canvas_url']}  {'运行中' if report['canvas_listening'] else '未启动'}")
    log(f"已装 skills : {', '.join(report['skills']) or '无'}")

    if report["blockers"]:
        log("")
        log("=== 阻塞项（必须解决） ===")
        for item in report["blockers"]:
            log(f"  - {item}")

    if report["manual_steps"]:
        log("")
        log("=== 需要人工完成 ===")
        for item in report["manual_steps"]:
            log(f"  - {item}")

    log("")
    log("=== 下一步 ===")
    log("  1. 启动服务：python bootstrap.py --start")
    log("  2. 打开 http://127.0.0.1:18610/admin 粘贴 Key（不要用 ?key= 形式，会进日志）")
    log("  3. 浏览器登录 https://muse.ai/ 并导入 Cookie 到账号池")
    log("  4. 自检：python tools/muse_studio.py doctor")
    log("  5. 生成锚点图：python tools/muse_studio.py image --prompt-file <file> --size 16:9")


def start_services(env: dict[str, str]) -> bool:
    """启动 muse2api（画布需要 Node，交由 start-canvas.bat）。"""
    python = venv_python()
    api_port = int(env.get("MUSE2API_PORT") or DEFAULT_API_PORT)
    if port_open(api_port):
        log(f"[start] muse2api 已在 {api_port} 运行")
        return False
    log(f"[start] 启动 muse2api（端口 {api_port}）")
    logs = ROOT / "canvas-data" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    out = open(logs / "muse2api.out.log", "ab")
    err = open(logs / "muse2api.err.log", "ab")
    creationflags = 0
    if IS_WINDOWS:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(
        [str(python), "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(api_port)],
        cwd=str(ROOT),
        stdout=out,
        stderr=err,
        creationflags=creationflags,
    )
    deadline = time.time() + 60
    while time.time() < deadline:
        if port_open(api_port):
            log("[start] muse2api 已就绪")
            return True
        time.sleep(1)
    warn("muse2api 启动后 60 秒内端口未就绪，请检查 canvas-data/logs/muse2api.err.log")
    return True


# ------------------------- 入口 -------------------------


def main() -> int:
    _force_utf8_output()
    parser = argparse.ArgumentParser(description="QmMuseStudio 一键安装器")
    parser.add_argument("--check", action="store_true", help="只自检，不修改任何文件")
    parser.add_argument("--start", action="store_true", help="安装后启动 muse2api")
    parser.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    args = parser.parse_args()

    try:
        python_exe, _ = detect_python()
        chromium = detect_chromium()

        if args.check:
            env = read_env()
            report = build_report(env, chromium, started=False)
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                print_report(report)
            return 2 if report["blockers"] else (1 if report["manual_steps"] else 0)

        with redirect_stdout(sys.stderr) if args.json else nullcontext():
            ensure_venv(python_exe)
            python = venv_python()
            install_requirements(python)
            ensure_dirs()
            env = ensure_env(chromium)
            started = start_services(env) if args.start else False
        report = build_report(env, chromium, started=started)

        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print_report(report)

        if report["blockers"]:
            return 2
        return 1 if report["manual_steps"] else 0

    except BootstrapError as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        else:
            print(f"错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
