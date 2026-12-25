bl_info = {
    "name": "MCP Blender Bridge",
    "author": "C-Lab",
    "version": (1, 0),
    "blender": (3, 6, 0),
    "location": "View3D > Sidebar > MCP",
    "description": "Local TCP socket bridge for MCP agent control",
    "category": "Development",
}

import bpy  # type: ignore  # Provided by Blender at runtime
import socket
import threading
import json
import queue

HOST = "127.0.0.1"
PORT = 9876

command_queue = queue.Queue()
server_socket = None
server_running = False


def execute_on_main_thread():
    while not command_queue.empty():
        cmd, response_queue = command_queue.get()
        try:
            cmd_type = cmd.get("type")
            if cmd_type == "get_scene_info":
                objects = [
                    {
                        "name": obj.name,
                        "type": obj.type,
                        "location": [round(v, 3) for v in obj.location],
                    }
                    for obj in bpy.data.objects
                ]
                response_queue.put({"status": "ok", "objects": objects})
            elif cmd_type == "exec_code":
                code = cmd.get("code", "")
                exec(code, {"bpy": bpy})
                response_queue.put({"status": "ok", "message": "Executed"})
            else:
                response_queue.put({"status": "error", "message": f"Unknown command: {cmd_type}"})
        except Exception as e:
            response_queue.put({"status": "error", "message": str(e)})
    return 0.1 if server_running else None


def handle_client(conn):
    with conn:
        data = conn.recv(65536)
        if not data:
            return
        try:
            cmd = json.loads(data.decode("utf-8"))
        except json.JSONDecodeError as e:
            conn.sendall(json.dumps({"status": "error", "message": str(e)}).encode("utf-8"))
            return

        response_queue = queue.Queue()
        command_queue.put((cmd, response_queue))
        result = response_queue.get(timeout=10)
        conn.sendall(json.dumps(result).encode("utf-8"))


def socket_loop():
    global server_socket, server_running
    server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_socket.bind((HOST, PORT))
    server_socket.listen(5)
    server_socket.settimeout(0.5)

    while server_running:
        try:
            conn, _ = server_socket.accept()
            threading.Thread(target=handle_client, args=(conn,), daemon=True).start()
        except socket.timeout:
            continue
        except OSError:
            break

    server_socket.close()


class MCP_OT_StartServer(bpy.types.Operator):
    bl_idname = "mcp.start_server"
    bl_label = "Start MCP Server"

    def execute(self, context):
        global server_running
        if not server_running:
            server_running = True
            threading.Thread(target=socket_loop, daemon=True).start()
            bpy.app.timers.register(execute_on_main_thread)
            self.report({"INFO"}, f"MCP Bridge listening on {HOST}:{PORT}")
        return {"FINISHED"}


class MCP_OT_StopServer(bpy.types.Operator):
    bl_idname = "mcp.stop_server"
    bl_label = "Stop MCP Server"

    def execute(self, context):
        global server_running
        server_running = False
        self.report({"INFO"}, "MCP Bridge stopped")
        return {"FINISHED"}


class MCP_PT_Panel(bpy.types.Panel):
    bl_label = "MCP Bridge"
    bl_idname = "MCP_PT_Panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "MCP"

    def draw(self, context):
        layout = self.layout
        if server_running:
            layout.label(text=f"Status: Listening ({PORT})", icon="CHECKMARK")
            layout.operator("mcp.stop_server", icon="PAUSE")
        else:
            layout.label(text="Status: Stopped", icon="X")
            layout.operator("mcp.start_server", icon="PLAY")


classes = (MCP_OT_StartServer, MCP_OT_StopServer, MCP_PT_Panel)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    global server_running
    server_running = False
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()