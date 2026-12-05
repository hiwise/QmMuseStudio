"""Minimal, auditable Git checkout tools for isolated experiment workers."""
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(sys.argv[1]).resolve()
PYTHON = sys.argv[2]

STRING = {"type": "string"}
TOOLS = {
    "list_paths": ("List tracked repo paths and current deliverable files. Filter by path prefix.",
                   {"prefix": STRING}, []),
    "read_files": ("Read UTF-8 text files in this checkout. Supply at most six relative paths.",
                   {"paths": {"type": "array", "items": STRING, "maxItems": 6}}, ["paths"]),
    "write_files": ("Write UTF-8 text artifacts inside deliverable/. Each object has path and text.",
                    {"files": {"type": "array", "items": {"type": "object",
                     "properties": {"path": STRING, "text": STRING}, "required": ["path", "text"]}}}, ["files"]),
    "move_file": ("Move an existing file inside deliverable/ without rewriting its bytes.",
                  {"source": STRING, "destination": STRING}, ["source", "destination"]),
    "dry_run": ("Run the checked-out Muse project CLI offline on a numbered deliverable shot.",
                {"shot": {"type": "integer", "minimum": 1, "maximum": 2}}, ["shot"]),
}


def local(raw, write=False):
    path = (ROOT / raw).resolve()
    bound = ROOT / "deliverable" if write else ROOT
    relative = path.relative_to(bound)
    if not relative.parts or any(part.casefold() == ".git" for part in relative.parts):
        raise ValueError("Only files inside the checkout, excluding Git metadata, are accessible")
    return path


def call(name, args):
    if name == "list_paths":
        prefix = args.get("prefix", "")
        files = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT, encoding="utf-8").split("\0")
        files.extend(path.relative_to(ROOT).as_posix() for path in (ROOT / "deliverable").rglob("*") if path.is_file())
        return sorted(path for path in set(files) if path and path.startswith(prefix))[:250]
    if name == "read_files":
        if len(args["paths"]) > 6:
            raise ValueError("Read up to six files at a time")
        return {raw: local(raw).read_text(encoding="utf-8-sig")[:30000] for raw in args["paths"]}
    if name == "write_files":
        for item in args["files"]:
            path = local(item["path"], write=True)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(item["text"], encoding="utf-8")
        return {"written": [item["path"] for item in args["files"]]}
    if name == "move_file":
        source = local(args["source"], write=True)
        target = local(args["destination"], write=True)
        if target.exists():
            raise ValueError("Destination exists")
        target.parent.mkdir(parents=True, exist_ok=True)
        source.rename(target)
        return {"moved": [args["source"], args["destination"]]}
    if name == "dry_run":
        if args["shot"] not in (1, 2):
            raise ValueError("Only shots 1 and 2 can be dry-run")
        env = {**os.environ, "PYTHONUTF8": "1", "MUSE2API_BASE_URL": "http://127.0.0.1:1", "MUSE2API_KEY": ""}
        result = subprocess.run([PYTHON, "tools/muse_studio.py", "project", "video", "deliverable",
                                 "--shot", str(args["shot"]), "--dry-run", "--json"], cwd=ROOT, env=env,
                                capture_output=True, encoding="utf-8", errors="replace", timeout=20)
        return {"exit": result.returncode, "stdout": result.stdout.replace(str(ROOT), "<checkout>"),
                "stderr": result.stderr.replace(str(ROOT), "<checkout>")}
    raise ValueError("Unknown tool")


for line in sys.stdin.buffer:
    req = json.loads(line)
    method = req.get("method")
    if "id" not in req:
        continue
    reply = {"jsonrpc": "2.0", "id": req["id"]}
    if method == "initialize":
        reply["result"] = {"protocolVersion": req["params"]["protocolVersion"],
                           "capabilities": {"tools": {}}, "serverInfo": {"name": "checkout", "version": "1"}}
    elif method == "tools/list":
        reply["result"] = {"tools": [
            {"name": name, "description": description,
             "inputSchema": {"type": "object", "properties": props, "required": required}}
            for name, (description, props, required) in TOOLS.items()]}
    elif method == "tools/call":
        params = req["params"]
        try:
            data = call(params["name"], params.get("arguments", {}))
            reply["result"] = {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}]}
        except (ValueError, OSError, KeyError, subprocess.SubprocessError) as error:
            reply["result"] = {"isError": True, "content": [{"type": "text", "text": str(error)}]}
    else:
        reply["error"] = {"code": -32601, "message": "Unsupported method"}
    print(json.dumps(reply, ensure_ascii=True), flush=True)

