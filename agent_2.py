import asyncio
import json
import os
import subprocess
import sys
import time
import urllib.request
import ollama
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from voice import record_and_transcribe

MODEL = "qwen3.5:9b-q4_K_M"

HY_DIR = r"E:\HY3D2\Hunyuan3D2_WinPortable\Hunyuan3D-2"
HY_PYTHON = r"E:\HY3D2\Hunyuan3D2_WinPortable\python_standalone\python.exe"
HY_MODELS = r"E:\HY3D2\models"
HY_URL = "http://127.0.0.1:8080"
BLENDER_EXE = r"C:\Users\pdas9\AppData\Roaming\Microsoft\Windows\Start Menu\Programs\Blender"
BLEND_FILE = r"E:\AI_ML\MCP_PROJECT\MCP_PROJECT.blend"

SYSTEM_PROMPT = """You are JARVIS, a 3D Blender engineering assistant.
When given a reference photo path:
1. Call generate_3d_from_photo to reconstruct the 3D mesh and import it into Blender grounded at Z=0.
2. Inspect the scene with get_scene_hierarchy.
3. Apply studio polish: add smooth shading or bevels, set realistic Principled BSDF materials (metallic/roughness matching the user's request), set a dark moody world background, add a warm key light and cool rim light, and aim the camera cleanly with set_camera_look_at.
4. Keep replies brief and ready for the next voice refinement.
5. After any major scene edit, material change, or model import, call save_blender_file to save a checkpoint before doing the next step."""


def unload_qwen():
    print("  [GPU] Unloading Qwen from VRAM...")
    try:
        ollama.generate(model=MODEL, prompt="", keep_alive=0)
    except Exception as e:
        print(f"  [GPU] Unload warning: {e}")


def wait_for_hunyuan(timeout=120):
    start = time.time()
    while time.time() - start < timeout:
        try:
            with urllib.request.urlopen(HY_URL, timeout=2) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(2)
    return False


def start_hunyuan():
    print("  [GPU] Starting Hunyuan3D-2 server...")
    env = os.environ.copy()
    env["HY3DGEN_MODELS"] = HY_MODELS
    env["HF_HUB_OFFLINE"] = "1"
    cmd = [
        HY_PYTHON,
        "-u",
        "-s",
        "gradio_app.py",
        "--h2",
        "--disable_tex",
        "--profile",
        "4",
    ]
    proc = subprocess.Popen(
        cmd,
        cwd=HY_DIR,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
    )
    if not wait_for_hunyuan():
        stop_hunyuan(proc)
        raise RuntimeError("Hunyuan3D-2 failed to start on port 8080.")
    print("  [GPU] Hunyuan3D-2 is ready.")
    return proc


def stop_hunyuan(proc):
    if proc is None:
        return
    print("  [GPU] Stopping Hunyuan3D-2 to free VRAM...")
    subprocess.run(
        ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(2)
    
def is_process_running(exe_name):
    result = subprocess.run(
        ["tasklist", "/FI", f"IMAGENAME eq {exe_name}"],
        capture_output=True,
        text=True,
    )
    return exe_name.lower() in result.stdout.lower()


def ensure_services_running():
    if not is_process_running("ollama.exe"):
        print("  [Startup] Starting Ollama...")
        subprocess.Popen(
            ["ollama", "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )
        time.sleep(3)

    if not is_process_running("blender.exe"):
        if os.path.isfile(BLENDER_EXE):
            print("  [Startup] Opening Blender...")
            args = [BLENDER_EXE]
            if os.path.exists(BLEND_FILE):
                args.append(BLEND_FILE)
            subprocess.Popen(
                args,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            time.sleep(5)
        elif os.path.exists(BLEND_FILE):
            print("  [Startup] Opening .blend file via Windows default app...")
            os.startfile(BLEND_FILE)
            time.sleep(5)
        else:
            print(f"  [Startup] Blender executable not found at: {BLENDER_EXE}")

async def run_agent():
    ensure_services_running()
    server_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "server.py")
    server_params = StdioServerParameters(
        command=sys.executable,
        args=[server_path],
    )

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            mcp_tools = await session.list_tools()

            ollama_tools = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.input_schema,
                    },
                }
                for tool in mcp_tools.tools
            ]

            print(f"Connected to Blender MCP ({len(ollama_tools)} tools loaded).")
            print(f"Using model: {MODEL}. Type 'exit' to quit.\n")

            messages = [{"role": "system", "content": SYSTEM_PROMPT}]

            while True:
                mode = input("Mode ('v' for voice, 'w' to write, 'p' for image, 'exit' to quit) > ").strip().lower()
                if mode in {"exit", "quit"}:
                    break
                if mode == "v":
                    user_input = record_and_transcribe()
                    print(f"\n[Heard] {repr(user_input)}\n")
                    if not user_input:
                        print("Nothing was heard. Try speaking louder or check your default mic.")
                        continue
                elif mode == "w":
                    user_input = input("You > ").strip()
                elif mode == "p":
                    img_path = input("Image path > ").strip().strip('"')
                    task = input("What should I do with it? > ").strip()
                    if not os.path.exists(img_path):
                        print(f"Image not found: {img_path}")
                        continue

                    unload_qwen()
                    hy_proc = None
                    gen_output = ""
                    try:
                        hy_proc = start_hunyuan()
                        print("  [Tool Call] generate_3d_from_photo")
                        gen_result = await session.call_tool(
                            "generate_3d_from_photo",
                            arguments={"image_path": img_path, "name": "HeroModel"},
                        )
                        gen_output = "\n".join(
                            item.text for item in gen_result.content if hasattr(item, "text")
                        )
                        print(f"  [Result] {gen_output}")
                    except Exception as e:
                        print(f"  [Error] {e}")
                        continue
                    finally:
                        stop_hunyuan(hy_proc)

                    if not gen_output or '"status": "error"' in gen_output:
                        print("Generation failed. Staying in prompt loop.")
                        continue

                    await session.call_tool("save_blender_file", arguments={})
                    user_input = (
                        f"The 3D model 'HeroModel' has already been generated from {img_path} "
                        f"and imported into Blender grounded at Z=0.\n"
                        f"Instruction: {task}\n"
                        f"Inspect the scene with get_scene_hierarchy first, then apply realistic "
                        f"Principled BSDF materials, lighting, camera framing, and save a checkpoint. "
                        f"Do NOT call generate_3d_from_photo again."
                    )
                else:
                    print("Invalid option. Enter 'v', 'w', 'p', or 'exit'.")
                    continue

                if not user_input:
                    continue

                messages.append({"role": "user", "content": user_input})

                while True:
                    response = ollama.chat(
                        model=MODEL,
                        messages=messages,
                        tools=ollama_tools,
                        think=True,
                        options={
                            "num_ctx": 16384,
                            "num_predict": 4096,
                        },
                    )
                    msg = response["message"]
                    messages.append(msg)

                    thinking = (msg.get("thinking") or "").strip()
                    if thinking:
                        print(f"\n  [Thinking]\n  {thinking}\n")

                    tool_calls = msg.get("tool_calls")
                    if not tool_calls:
                        content = (msg.get("content") or "").strip()
                        if content:
                            print(f"\nAgent > {content}\n")
                        else:
                            print("\nAgent > [No final content or tool call — check [Thinking] above]\n")
                        break

                    for call in tool_calls:
                        fn_name = call["function"]["name"]
                        fn_args = call["function"]["arguments"]
                        print(f"  [Tool Call] {fn_name}({json.dumps(fn_args)})")

                        result = await session.call_tool(fn_name, arguments=fn_args)
                        tool_output = "\n".join(
                            item.text for item in result.content if hasattr(item, "text")
                        )
                        print(f"  [Result] {tool_output}")

                        messages.append({
                            "role": "tool",
                            "tool_name": fn_name,
                            "content": tool_output,
                        })

                        if fn_name != "save_blender_file" and '"status": "ok"' in tool_output:
                            await session.call_tool("save_blender_file", arguments={})


if __name__ == "__main__":
    asyncio.run(run_agent())