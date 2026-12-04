"""Quota-looking history text must not abort the current generation.

The Muse page body also contains the left thread list and the right project
log. A historical summary such as "因额度不足未调用" is not evidence that
the current turn failed. Only a new agent bubble or a new visible toast may
raise the quota error.

Run directly; no browser, account, network or sleep is required.
"""
import ast
import json
from pathlib import Path
import re
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "engine.py"


def load_waiter(path):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    engine = next(n for n in tree.body
                  if isinstance(n, ast.ClassDef) and n.name == "MuseEngine")
    names = {"_wait_attachment", "_clean_model_text", "_media_refusal_text",
             "_media_status_pending", "_media_service_busy"}
    methods = [n for n in engine.body
               if (isinstance(n, ast.FunctionDef) and n.name in names) or (
                   isinstance(n, ast.Assign)
                   and any(isinstance(t, ast.Name) and t.id.startswith("_SERVICE_BUSY")
                           for t in n.targets))]
    module = ast.Module(body=[
        ast.ClassDef(name="MuseGenerationError",
                     bases=[ast.Name(id="RuntimeError", ctx=ast.Load())],
                     keywords=[], body=[ast.Pass()], decorator_list=[]),
        ast.ClassDef(name="MuseModelRefusalError",
                     bases=[ast.Name(id="MuseGenerationError", ctx=ast.Load())],
                     keywords=[], body=[ast.Pass()], decorator_list=[]),
        ast.ClassDef(name="MuseServiceBusyError",
                     bases=[ast.Name(id="MuseGenerationError", ctx=ast.Load())],
                     keywords=[], body=[ast.Pass()], decorator_list=[]),
        ast.ClassDef(name="Waiter", bases=[], keywords=[], body=methods,
                     decorator_list=[]),
    ], type_ignores=[])
    scope = {"re": re, "json": json}
    exec(compile(ast.fix_missing_locations(module), str(path), "exec"), scope)
    return scope


def run(state, base_notices=(), timeout=1.5):
    scope = load_waiter(SOURCE)
    clock = SimpleNamespace(now=0.0)

    def sleep(seconds):
        clock.now += seconds

    scope["time"] = SimpleNamespace(time=lambda: clock.now, sleep=sleep)
    waiter = scope["Waiter"]()
    waiter.page = SimpleNamespace(
        js=lambda script: json.dumps(state)
        if "hatch-chat-groupable-bubble" in script else "[]")
    waiter.attachments = lambda: []
    waiter._scroll_bottom = lambda: None
    try:
        waiter._wait_attachment(
            "", timeout, "image", base_agent_cnt=1, base_att_cnt=0,
            base_notices=set(base_notices))
    except scope["MuseGenerationError"] as exc:  # noqa: BLE001
        return str(exc)
    return ""


def main():
    sidebar_history = {
        "cnt": 1, "txt": "", "stop": True,
        "tail": "历史记录：输出了复刻分镜剧本但 Opus 5.5 因额度不足未调用",
        "notices": [], "path": "/thread/current",
    }
    assert run(sidebar_history) == "", "sidebar quota text must be ignored"

    current_bubble = {
        "cnt": 2, "txt": "账号额度不足，请升级套餐", "stop": False,
        "tail": "历史记录：因额度不足未调用",
        "notices": [], "path": "/thread/current",
    }
    assert "账号额度不足" in run(current_bubble), "new agent bubble must raise"

    new_toast = {
        "cnt": 1, "txt": "", "stop": True,
        "tail": "历史记录：因额度不足未调用",
        "notices": ["账号额度不足"], "path": "/thread/current",
    }
    assert "账号额度不足" in run(new_toast), "new visible toast must raise"
    assert run(new_toast, base_notices={"账号额度不足"}) == "", \
        "a toast already visible before send must be ignored"

    print("PASS: quota detection ignores sidebar history and only follows the current turn")


if __name__ == "__main__":
    main()
