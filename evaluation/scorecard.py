"""Join the frozen ablation results and report observed transcript access."""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median

from run import PROTOCOL


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def transcript(path):
    opened = set()
    usage = Counter()
    calls = Counter()
    flags = []
    completed = False
    for line in path.read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        if event["type"] == "turn.completed":
            completed = True
            usage.update(event.get("usage") or {})
        if event["type"] == "turn.failed":
            flags.append(event["error"]["message"])
        if event["type"] != "item.completed":
            continue
        item = event["item"]
        kind = item["type"]
        if kind in {"agent_message", "reasoning"}:
            continue
        if kind != "mcp_tool_call" or item.get("server") != "checkout":
            flags.append(f"unexpected tool: {kind}/{item.get('server')}")
            continue
        tool = item["tool"]
        calls[tool] += 1
        if tool != "read_files":
            continue
        result = (item.get("result") or {}).get("content") or []
        if result and item.get("status") == "completed":
            try:
                files = json.loads(result[0]["text"])
            except (KeyError, ValueError):
                continue
            if isinstance(files, dict):
                opened.update(files)
        for raw in item["arguments"]["paths"]:
            path = raw.replace("\\", "/")
            parts = path.lower().split("/")
            if path.startswith("/") or ":" in path or {"..", ".git", "evaluation"}.intersection(parts):
                flags.append(f"out-of-scope read attempt: {raw}")
    return completed, sorted(opened), dict(usage), dict(calls), flags


def summarize(root, judge_root=None):
    judge_root = judge_root or root
    conditions = load(root / "conditions.json")
    judgments = load(judge_root / "judgments.json")
    groups = {condition: [] for condition in conditions}
    opened_by_condition = {condition: set() for condition in conditions}
    for result in load(root / "probes.json"):
        condition = result["condition"]
        completed, opened, usage, calls, flags = transcript(
            root / "transcripts" / (result["id"] + ".jsonl")
        )
        verdict = judgments.get(result["blind"], {})
        points = {key: verdict.get(key) for key in ("story", "production", "sync")}
        packet = judge_root / "blinded" / (result["blind"] + ".json")
        if packet.is_file() and result["id"] in packet.read_text(encoding="utf-8"):
            flags.append("worker checkout identifier present in judge input")
        valid = (
            completed and result["worker_exit"] == 0 and not flags
            and "probe_error" not in result and type(result.get("automation")) is int
            and all(type(value) is int and 0 <= value <= 2 for value in points.values())
        )
        groups[condition].append({
            "replicate": result["replicate"], "automation": result.get("automation"),
            "judge": points, "total": result["automation"] + sum(points.values()) if valid else None,
            "usage": usage, "tools": calls, "opened": opened, "flags": flags,
        })
        opened_by_condition[condition].update(opened)
    medians = {}
    for condition, rows in groups.items():
        rows.sort(key=lambda row: row["replicate"])
        scores = [row["total"] for row in rows if row["total"] is not None]
        medians[condition] = median(scores) if len(scores) == PROTOCOL["replicates"] else None
    selected = None
    if all(score is not None for score in medians.values()):
        selected = "C"
        for condition in ("B", "A"):
            if medians[condition] - medians[selected] >= 2:
                selected = condition
    return {
        "samples": groups, "medians": medians, "selected": selected,
        "never_opened_by_read_files": {
            condition: sorted(set(details["paths"]) - opened_by_condition[condition])
            for condition, details in conditions.items()
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--judge-root", type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(args.root, args.judge_root), ensure_ascii=False, indent=2))
