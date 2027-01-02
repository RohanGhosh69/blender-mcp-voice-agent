# C-Lab Project (2B) — Voice-Controlled 3D Blender Scene Agent (MCP)

**AI Project 2 · C-Lab Project (2B)**

> This repository is an official build under **C-Lab**, developed as second **AI Project** on the **AI Project Path**—engineered for local-first, production-minded 3D automation with zero cloud dependencies.

> ### 🌐 Live Showcase Website
> **(https://blender-mcp-showcase.pages.dev/)**
> 
> *Visit the website for the interactive architecture breakdown, visual demos, and full project overview before diving into the setup below.*

A fully local AI agent powered by **Ollama** (`qwen3.5:9b-q4_K_M`), **Model Context Protocol (MCP)**, **Faster-Whisper**, and **Hunyuan3D-2** that builds, modifies, lights, and populates Blender scenes using voice, text, or reference images. Engineered for consumer hardware using sequential GPU VRAM swapping so a reasoning LLM and a 3D diffusion model never compete for memory.

---

## Table of Contents

- [Architecture](#architecture)
- [Project Structure](#project-structure)
- [Complete Execution Flow](#complete-execution-flow)
- [Sequential VRAM Swapping (Image-to-3D)](#sequential-vram-swapping-image-to-3d)
- [MCP Tool Reference](#mcp-tool-reference)
- [Prerequisites & Hardware Sizing](#prerequisites--hardware-sizing)
- [Setup & Installation](#setup--installation)
- [Usage](#usage)
- [Verification & Troubleshooting](#verification--troubleshooting)
- [Security Note](#security-note)

---

## Architecture

```text
  Voice (v) / Text (w) / Image (p)
                 │
                 ▼
  ┌─────────────────────────────────────────┐
  │  agent_2.py (Orchestrator + Agent Loop) │
  │  • Ollama: qwen3.5:9b-q4_K_M (think)    │
  │  • Faster-Whisper: base.en (CPU int8)   │
  │  • Sequential VRAM Swap Manager         │
  └──────────────────┬──────────────────────┘
                     │  MCP (stdio)
                     ▼
  ┌─────────────────────────────────────────┐
  │  server.py (MCPServer Tool Layer)       │
  └───┬─────────────────────────────────┬───┘
      │ TCP Socket (127.0.0.1:9876)     │ Gradio Client (127.0.0.1:8080)
      ▼                                 ▼
  ┌─────────────────────────┐   ┌───────────────────────────────┐
  │  addon.py (Blender)     │   │  Hunyuan3D-2 WinPortable      │
  │  • Thread-safe Queue    │   │  • Offline (HF_HUB_OFFLINE=1) │
  │  • Main-thread Timers   │   │  • Low-memory --profile 4     │
  └─────────────────────────┘   └───────────────────────────────┘
```

---

## Project Structure

```text
├── addon.py            # Blender add-on (local TCP socket server + N-panel UI)
├── agent_2.py          # Main entry point, Ollama loop, startup & VRAM manager
├── server.py           # MCPServer exposing Blender & Hunyuan3D-2 tools
├── voice.py            # Local push-to-talk audio capture + Faster-Whisper STT
├── start_jarvis.bat    # Windows launcher (starts Ollama, Blender & agent_2.py)
├── test_bridge.py      # Standalone smoke test for the Blender TCP socket
├── requirements.txt    # Python dependencies for the MCP agent
├── .env.example        # Environment configuration template
├── .gitignore          # Excludes .env, caches, backups & generated assets
└── README.md           # Documentation
```

---

## Complete Execution Flow

1. **Auto-Startup (`ensure_services_running`)**
   Running `agent_2.py` (or `start_jarvis.bat`) checks if `ollama.exe` and `blender.exe` are already running, launches them if not, opens your configured `.blend` file, and spawns `server.py` over MCP `stdio` to dynamically load all available Blender tools.
2. **Input Modes**
   - **Voice (`v`):** Press `Enter` to start recording and `Enter` to stop. Audio is transcribed locally via **Faster-Whisper** (`base.en`, CPU `int8`), keeping GPU VRAM completely free for Ollama and Hunyuan3D-2.
   - **Text (`w`):** Type scene instructions directly in the terminal.
   - **Image-to-3D (`p`):** Provide a local reference image path and a styling instruction to trigger the sequential VRAM swap pipeline below.
3. **Agent Loop & Tool Calling**
   The agent sends your prompt and tool schemas to Ollama (`think=True`, `num_ctx=16384`, `num_predict=4096`). Qwen reasons through the task, invokes MCP tools sequentially, reads each JSON result, and continues until the scene matches your request.
4. **Thread-Safe Blender Execution (`addon.py`)**
   `server.py` sends JSON payloads over `127.0.0.1:9876`. `addon.py` queues incoming commands on a background socket thread and executes them safely on Blender's main thread via `bpy.app.timers` every `0.1s`.
5. **Auto-Checkpointing**
   After every successful scene-editing tool call (excluding `save_blender_file` itself), `agent_2.py` automatically calls `save_blender_file` to save in place—or create a timestamped backup inside `saves/` if no `.blend` file is currently open.

---

## Sequential VRAM Swapping (Image-to-3D)

Running a 9B language model and a 3D diffusion model simultaneously exceeds VRAM on most laptops and mid-range GPUs. Selecting `p` mode automates a clean handoff:

1. **Pause / Unload Qwen:** Calls `ollama.generate(model=MODEL, prompt="", keep_alive=0)` to immediately evict the LLM from GPU VRAM.
2. **Launch Hunyuan3D-2 Offline:** Starts `gradio_app.py` inside Hunyuan3D-2 WinPortable's standalone Python environment with `HF_HUB_OFFLINE=1`, `--h2`, `--disable_tex`, and `--profile 4` (low-memory mode), then polls `http://127.0.0.1:8080` until ready (up to 120 seconds).
3. **Generate & Import Mesh:** Invokes the `generate_3d_from_photo` MCP tool (`steps=35`, `guidance_scale=6.5`, `octree_resolution=320`, `check_box_rembg=True`). `import_3d_model` normalizes the mesh height to `1.8` units, names it `HeroModel`, and grounds its bounding box at `Z=0`.
4. **Terminate Hunyuan3D-2:** Runs `taskkill /F /T /PID` inside a `finally` block to kill the entire Hunyuan process tree and reclaim 100% of VRAM—even if generation raises an error.
5. **Checkpoint & Resume Qwen:** Saves the Blender scene, injects a follow-up prompt telling Qwen that `HeroModel` is already generated and grounded (and **not** to call `generate_3d_from_photo` again), and reloads Qwen to inspect `get_scene_hierarchy`, apply Principled BSDF materials, configure warm key / cool rim lighting, frame the camera, and save a final checkpoint.

---

## MCP Tool Reference

All tools are exposed by `server.py` via `MCPServer("BlenderBridge")`:

| Tool                     | Purpose                                                                   |
| :----------------------- | :------------------------------------------------------------------------ |
| `get_scene_hierarchy`    | List all objects in the scene with type and XYZ location                  |
| `add_object`             | Add a primitive (`cube`, `sphere`, `cylinder`, `plane`, `cone`, `monkey`) |
| `move_or_scale`          | Move or uniformly scale an existing object by name                        |
| `set_material_color`     | Apply a Principled BSDF solid color material (`#RRGGBB`) and roughness    |
| `add_modifier`           | Apply `BEVEL`, `SUBSURF`, or `SOLIDIFY` and optional smooth shading       |
| `add_light`              | Add a `POINT`, `SUN`, `SPOT`, or `AREA` light with energy and color       |
| `set_camera_look_at`     | Move or create the active camera and aim it at an XYZ target              |
| `set_world_background`   | Set world background hex color and lighting strength                      |
| `import_3d_model`        | Import `.glb`, `.gltf`, or `.obj`, normalize height, and ground at `Z=0`  |
| `generate_3d_from_photo` | Generate a 3D mesh via Hunyuan3D-2 and import it into Blender             |
| `execute_bpy_snippet`    | Run custom Blender Python (`bpy`) code for advanced operations            |
| `clear_scene`            | Delete all objects in the current Blender scene                           |
| `save_blender_file`      | Save the active `.blend` file or write a timestamped backup               |

---

## Prerequisites & Hardware Sizing

- **Operating System:** Windows 10 / 11
- **Blender:** 3.6 or newer
- **Python:** 3.10 or newer
- **Ollama:** Installed locally with your selected model pulled:
  ```bash
  ollama pull qwen3.5:9b-q4_K_M
  ```
- **Hunyuan3D-2 WinPortable _(Required for Image-to-3D)_:**
  You **must** download **Hunyuan3D-2** and its model weights locally for `p` mode to work. **Qwen is a text/reasoning LLM and cannot generate 3D meshes from images on its own.** Without Hunyuan3D-2 installed and configured in `.env`, the agent can only place primitives, edit materials/lighting, and modify existing objects in Blender.

> **Choose Local Models for Your Hardware:** Pick your Ollama model, quantization, and Hunyuan3D-2 memory profile **in accordance with your device's RAM and GPU VRAM**. The default `qwen3.5:9b-q4_K_M` model and Hunyuan3D-2 `--profile 4` flag are tuned for a **16 GB RAM laptop with an entry-to-mid-range RTX GPU**.
>
> - **Lower RAM/VRAM:** Change `OLLAMA_MODEL` in `.env` to a smaller or more heavily quantized model.
> - **Higher VRAM:** You can run larger Ollama models or adjust Hunyuan3D-2's `--profile` flag in `agent_2.py`.

---

## Setup & Installation

### 1. Clone the Repository

```bash
git clone [https://github.com/RohanGhosh69/blender-mcp-voice-agent.git](https://github.com/RohanGhosh69/blender-mcp-voice-agent.git)
cd blender-mcp-voice-agent
```

### 2. Install Python Dependencies

```bash
pip install -r requirements.txt
```

_(Hunyuan3D-2 runs inside its own isolated `python_standalone\python.exe` runtime and is not installed via `requirements.txt`.)_

### 3. Configure Environment Variables

Copy `.env.example` to `.env`:

```bash
copy .env.example .env
```

Edit `.env` with your local paths:

```env
OLLAMA_MODEL=qwen3.5:9b-q4_K_M
BLENDER_HOST=127.0.0.1
BLENDER_PORT=9876
HY_DIR=C:\path\to\Hunyuan3D2_WinPortable\Hunyuan3D-2
HY_PYTHON=C:\path\to\Hunyuan3D2_WinPortable\python_standalone\python.exe
HY_MODELS=C:\path\to\Hunyuan3D2_models
HY_URL=[http://127.0.0.1:8080](http://127.0.0.1:8080)
BLENDER_EXE=C:\Program Files\Blender Foundation\Blender\blender.exe
BLEND_FILE=.\MCP_PROJECT.blend
```

_(Also update `BLENDER_EXE` inside `start_jarvis.bat` if you plan to use the batch launcher.)_

### 4. Install & Start the Blender Add-on

1. Open Blender and go to **Edit → Preferences → Add-ons → Install...**
2. Select `addon.py` and enable **MCP Blender Bridge**.
3. In the **3D Viewport**, press `N` to open the sidebar, switch to the **MCP** tab, and click **Start MCP Server**.
4. Confirm the status reads `Status: Listening (9876)`.
5. Keep in mind the Local Blender file you get from the repo has a heavy Pikachu model so if the file fails to load on your device, just delete it and create a new default file—or tell the agent in the terminal and it will handle it.

---

## Usage

Launch via the Windows batch script:

```bash
start_jarvis.bat
```

Or run directly from your terminal:

```bash
python agent_2.py
```

When prompted:

- Enter `v` for push-to-talk **voice** input.
- Enter `w` to **type** a command.
- Enter `p` to generate a 3D model from a **reference image** and style it in Blender.
- Enter `exit` or `quit` to close the session.

---

## Verification & Troubleshooting

To verify the Blender socket bridge independently before launching the agent:

```bash
python test_bridge.py
```

It should print your current scene hierarchy and add a UV sphere at `(2, 0, 1)`.

| Issue                             | Cause / Fix                                                                                                                     |
| :-------------------------------- | :------------------------------------------------------------------------------------------------------------------------------ |
| `Cannot connect to Blender`       | Open Blender's `N` sidebar → **MCP** tab and click **Start MCP Server**. Ensure `BLENDER_PORT` matches `9876`.                  |
| `Nothing was heard` in voice mode | Verify your default Windows microphone is active and not muted; speak clearly between pressing `Enter`.                         |
| `Hunyuan3D-2 failed to start`     | Confirm `HY_DIR`, `HY_PYTHON`, and `HY_MODELS` exist in `.env` and weights are downloaded for offline use (`HF_HUB_OFFLINE=1`). |
| Out of VRAM / slow responses      | Lower `OLLAMA_MODEL` size/quantization in `.env` and ensure no other GPU-heavy apps are open during `p` mode.                   |
| Blender doesn't auto-launch       | Verify `BLENDER_EXE` points directly to `blender.exe` (not a Start Menu shortcut folder).                                       |

---

## Security Note

`addon.py` executes incoming Python snippets using `exec(code, {"bpy": bpy})` over a local TCP socket. **Never expose port `9876` to a public network or bind `BLENDER_HOST` to `0.0.0.0`.** Keep `BLENDER_HOST` strictly set to `127.0.0.1` (localhost only).

---

_Built as **AI Project 2** under **C-Lab Project (2A)** by Rohan Ghosh._
