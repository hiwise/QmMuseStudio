# QmMuseStudio

[简体中文](README.md) · **English**

QmMuseStudio is a local workspace for making Muse videos with Codex or another agent harness. It combines the MUSE2API gateway, a Reference Studio for planning and generating shots, an Infinite Canvas integration, and four project-level skills.

## Install with an agent harness

Give Codex or another harness that can run commands on your machine the repository URL and ask it to install QmMuseStudio. You can paste this into your harness:

```text
Install https://github.com/hiwise/QmMuseStudio on this machine. Clone the repository, read AGENT-SETUP.md, run python bootstrap.py --start --json, and tell me which steps I still need to complete in the browser.
```

To install from a terminal, use Git and Python 3.10 or newer. Use Chrome, Chromium, or Edge to sign in to Muse. Infinite Canvas also requires Node.js 22 or newer, and frame extraction and clip stitching require FFmpeg and ffprobe.

```bash
git clone https://github.com/hiwise/QmMuseStudio.git
cd QmMuseStudio
python bootstrap.py --start --json
```

The installer creates `.venv`, installs dependencies, creates `.env` and a local `MUSE2API_KEY` if needed, and starts the Muse gateway. Its JSON report lists any remaining manual steps. Exit code `0` means the checks passed, `1` means manual steps remain, and `2` means setup failed or a prerequisite is missing. Run `python bootstrap.py --check --json` for a read-only check. [Agent setup reference (Chinese)](AGENT-SETUP.md)

## First run

1. Sign in to [Muse](https://muse.ai/) in your browser. Load the repository’s `extension/` directory as an unpacked Chrome or Edge extension, then use it to import your signed-in session into the local gateway. Open [Account management](http://127.0.0.1:18610/admin) and test the imported account.
2. Open [Reference Studio](http://127.0.0.1:18610/studio) to organize references, prepare shot prompts, and review results.
3. To work on the canvas, run `start.bat` on Windows. On other platforms, run the command below from the repository root. Open [Infinite Canvas](http://127.0.0.1:17371) and keep the specific project page open while using `export`, `import`, or `push`.

```bash
npx -y @basketikun/infinite-canvas@latest serve --data-dir ./canvas-data --port 17371
```

## Plan, generate, and review

| Tool | What it does |
| --- | --- |
| Reference Studio | Organizes project-wide anchors and per-shot image, video, audio, and document references. It assembles six-part prompts and lets you review and reuse generated clips. |
| `tools/muse_studio.py` | Checks the service, searches the bundled prompt library, validates shot requests, and submits or looks up generation tasks. |
| `tools/muse_canvas.py` | Moves shot groups and reference assets between an open canvas and a project package, then pushes the results back to the canvas. |
| `.agents/skills/` | Bundles four skills for preproduction, prompt writing, generation in the local studio, and canvas collaboration. |

Run the CLI with the project’s virtual environment. Use `.venv\Scripts\python.exe` on Windows or `.venv/bin/python` on macOS and Linux. Start with `tools/muse_studio.py doctor --json` and use `video --dry-run` to validate a shot before submission. Generate project anchor images with the local `muse-image` model. Get explicit confirmation from the user before submitting a video generation task. Use the original task ID to check a timed-out request. [Project instructions (Chinese)](AGENTS.md)

## Documentation

- One-click setup and a first-project walkthrough. [Setup tutorial v3 (Chinese)](docs/tutorials/QmMuseStudio-从零搭建教程-v3.md)
- Workbench, CLI, and canvas commands. [Reference Studio guide (Chinese)](docs/MUSE-STUDIO.md)
- Project workflow from script to finished video. [Production playbook (Chinese)](docs/PLAYBOOK.md)

## Open-source acknowledgments

Thanks to the maintainers and contributors of the projects below. QmMuseStudio preserves the original MUSE2API commit history and license. The bundled prompt library retains the original author credits and links.

| Project | How QmMuseStudio uses it | License |
| --- | --- | --- |
| [MUSE2API](https://github.com/czg86389-hub/muse2api) | Local Muse gateway, OpenAI-compatible API, and account management | MIT |
| [Infinite Canvas](https://github.com/basketikun/infinite-canvas) | Visual asset organization, shot grouping, and clip review | MIT |
| [muse-video-skill](https://github.com/LuoJiangYong/muse-video-skill) | Foundation for scripts, storyboards, and asset planning in `muse-video-preproduction` | MIT |
| [muse-video-prompt-skill](https://github.com/masonmosen/muse-video-prompt-skill) | Prompt structure and single-shot validation in `muse-video-prompt` | MIT |
| [muse-video-prompts](https://github.com/apimodels/muse-video-prompts) | 205 example video prompts bundled in the studio | CC BY 4.0 |

[Project license](LICENSE) · [Third-party notices (Chinese)](THIRD_PARTY_NOTICES.md) · [Prompt library license](vendor/muse-video-prompts/LICENSE)

## Questions and feedback

If you run into an issue, feel free to follow me on X and reach out with questions or feedback. [X · @hiwise_aigc](https://x.com/hiwise_aigc)
