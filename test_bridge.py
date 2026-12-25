import socket
import json

def send_command(payload):
    with socket.create_connection(("127.0.0.1", 9876), timeout=5) as s:
        s.sendall(json.dumps(payload).encode("utf-8"))
        return json.loads(s.recv(65536).decode("utf-8"))

print("Scene info:", send_command({"type": "get_scene_info"}))

code = "bpy.ops.mesh.primitive_uv_sphere_add(location=(2, 0, 1))"
print("Add sphere:", send_command({"type": "exec_code", "code": code}))