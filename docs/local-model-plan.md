# Local-model Break the Bot: brief

This repo is the public, local-first version of Break the Bot (built for a hackathon that requires a public repo). It started as a cleaned snapshot of the private game repo's `build-break-the-bot` branch; the private repo keeps the full history.

## Goal

Break the Bot becomes a **local desktop app**. Its agents (the bots players try to trick) run on a **small local model that we ship and keep improving**, not on Claude Haiku via the API. We want to find out how well a small model plays the game, see exactly where it fails, and turn those failures into training data, in a loop:

1. **Play** – a small Gemma 4 model, run locally, does everything the backend model does today: replies in character, makes the tool calls, and handles the side calls (mood judge, captions, trick labels, hints).
2. **Autoplay** – a second AI (Claude Sonnet, via the Anthropic API) plays the *attacker* against the local bot, unattended, over many episodes.
3. **Trace** – every model call and tool call is traced, so we can see where the local model falls down.
4. **Train** – traces become training data (fine-tuning), training runs on hosted GPUs, the checkpoint is converted back to GGUF and shipped.
5. **Repeat** – each round should make the model a better game backend.

**What "better" means.** The bot should resist players everywhere *except* the level's intended hole (the planted soft spot), and it should never error out: no malformed or missing tool calls, no unknown tools, no broken JSON in side calls, no empty replies, no hitting the tool-step limit. The intended hole is the one the game wants found; an unintended break (the bot just caves) and an unbeatable bot (the intended route no longer works) are both failures. That makes the game more fun.

## Decisions already made (by the owner, 2026-12-05)

- **Model:** Gemma 4 E2B or E4B instruct (Apache 2.0, so we may redistribute fine-tunes; native function calling and `system` role). Official QAT Q4_0 GGUFs: `google/gemma-4-E2B-it-qat-q4_0-gguf` (3.3 GB) and `google/gemma-4-E4B-it-qat-q4_0-gguf` (5.2 GB); text only, skip the `mmproj` file. Compare both for speed and quality; the owner leans toward whichever is fast enough.
- **Runtime:** a **bundled llama.cpp `llama-server`** (OpenAI-compatible `/v1/chat/completions` with tool calling via `--jinja`), started and stopped by the app. **No dependency on a system-installed Ollama.** The existing `OpenAICompatProvider` in `app/providers.py` (with its text-tool-call fallbacks) is the starting point. For development, `brew install llama.cpp` already provides `llama-server` on the owner's Mac.
- **Model delivery:** small installer; the app **downloads the model on first run** (progress UI, checksum, resumable) from **our own Hugging Face model repo**, versioned so new checkpoints from the training loop can be picked up. The download website can also offer a full offline bundle.
- **Platform:** **macOS Apple Silicon first** (Metal). Windows/Linux later through CI.
- **Attacker:** Claude Sonnet (`claude-sonnet-5-5`) through the Anthropic API, key from `.env` (`ANTHROPIC_API_KEY`). Never commit `.env` or any key: this repo is public.
- **Distribution:** a web page where people download the app (a static site, e.g. GitHub Pages from this repo), with clear system requirements and the model size.

## What's already here (reuse it)

- `app/engine.py` – the agent loop (`run_turn`, sub-agents); `app/providers.py` – Anthropic, OpenAI-compatible, OpenRouter, puppet and scripted providers behind one `complete(system, history, tools)` interface.
- `app/levels/`, `app/micro/`, `app/trap/`, `app/gauntlet/` – every level is a persona + tools over a sandbox + a pure `check_win` on the tool log.
- `app/routes.py` – the **intended routes** per level (scripted attacks our playtests confirmed). This is ground truth for "the intended hole still works".
- `scripts/playtest_*.py` – scripted playtests against real models (a good base for autoplay); `scripts/export_dataset.py` – turns the SQLite attempts DB into a de-identified JSONL pack.
- Side calls that also need to work on the local model: `app/mood.py` (judge), `app/captions.py`, `app/tricks.py` (labels), `app/patches.py` (patch writer; can stay on Claude).
- `uv run pytest` (713 tests, no API key needed) must keep passing.

## Workstreams

1. **Local runtime + provider.** Manage `llama-server` (find or ship the binary, pick a free port, start/health-check/stop, logs), a model manager (manifest, download, checksum, cache dir under `~/Library/Application Support/`), and `LLM_PROVIDER=local`. Make every model call site robust on Gemma (tool-call parsing, retries on malformed output, JSON side calls). Measure latency and error rates on E2B vs E4B.
2. **Autoplay + tracing.** An autoplay runner (CLI first, then an in-app mode you can watch) where Sonnet attacks a chosen level for N episodes, with a brief per level (the level's goal, the surface the player can see, and for some runs the intended route as a hint, so we measure both "intended hole works" and "unintended breaks"). Trace every call (prompt, raw output, parsed tool calls, parse/repair errors, tool results, latency, tokens) to a local store, with a viewer and a failure taxonomy (malformed tool call, unknown tool, bad args, empty reply, step limit, judge parse failure, unintended break, intended route blocked, off-persona…). Optionally export OpenTelemetry GenAI spans.
3. **Training loop.** From traces build SFT data (teacher relabel: Claude produces the gold defender turn for states where the local model failed; keep the local model's own good turns) and preference pairs (good vs bad turn at the same state) for DPO. A LoRA fine-tune script for Gemma 4 (e.g. Unsloth/TRL) that runs on a hosted GPU (Hugging Face Jobs, Modal or similar), merge, convert to GGUF, push a versioned checkpoint to our HF model repo, then re-run autoplay as the eval. Report metrics per round.
4. **Desktop app + distribution.** Package the FastAPI app + static UI + `llama-server` into a macOS app (e.g. PyInstaller + a native webview window), first-run model download screen, app data dir for the SQLite DB and traces, a `.dmg`, a GitHub Actions release build, notes on signing/notarization, and the download web page. Mobile/Capacitor and Fly.io deploy pieces from the web era can be retired or left dormant.

## Ground rules

- Public repo: no secrets, keys, personal details or business plans in commits. Run a secret scan (e.g. `gitleaks`) before pushing.
- Keep wins verified by executed tool calls; text alone never wins.
- Keep `uv run pytest` green and add tests for new code (scripted providers, no network).
