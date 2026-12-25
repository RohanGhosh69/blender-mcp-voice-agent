import socket
import json
import os
import time
from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer
from gradio_client import Client, handle_file

load_dotenv()

BLENDER_HOST = os.getenv("BLENDER_HOST", "127.0.0.1")
BLENDER_PORT = int(os.getenv("BLENDER_PORT", "9876"))
HY_URL = os.getenv("HY_URL", "http://127.0.0.1:8080/")

mcp = MCPServer("BlenderBridge")


def send_to_blender(payload: dict) -> dict:
    try:
        with socket.create_connection((BLENDER_HOST, BLENDER_PORT), timeout=10) as s:
            s.sendall(json.dumps(payload).encode("utf-8"))
            data = s.recv(65536)
            return json.loads(data.decode("utf-8"))
    except ConnectionRefusedError:
        return {"status": "error", "message": "Cannot connect to Blender. Start the MCP server in Blender's N sidebar."}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@mcp.tool()
def get_scene_hierarchy() -> str:
    """List every object currently in the Blender scene along with its type and XYZ location."""
    res = send_to_blender({"type": "get_scene_info"})
    return json.dumps(res, indent=2)


@mcp.tool()
def add_object(kind: str, name: str = "Default_Object", location_x: float = 0.0, location_y: float = 0.0, location_z: float = 0.0) -> str:
    """Add a primitive object to Blender. Allowed kind values: cube, sphere, cylinder, plane, cone, monkey."""
    ops_map = {
        "cube": "primitive_cube_add",
        "sphere": "primitive_uv_sphere_add",
        "cylinder": "primitive_cylinder_add",
        "plane": "primitive_plane_add",
        "cone": "primitive_cone_add",
        "monkey": "primitive_monkey_add",
    }
    op = ops_map.get(kind.lower())
    if not op:
        return json.dumps({"status": "error", "message": f"Unsupported kind '{kind}'. Choose from: {list(ops_map.keys())}"})

    code = f"bpy.ops.mesh.{op}(location=({location_x}, {location_y}, {location_z}))\n"
    if name:
        code += f"bpy.context.active_object.name = {json.dumps(name)}\n"
    res = send_to_blender({"type": "exec_code", "code": code})
    return json.dumps(res)


@mcp.tool()
def move_or_scale(object_name: str, location_x: float | None = None, location_y: float | None = None, location_z: float | None = None, scale: float | None = None) -> str:
    """Move or uniformly scale an existing Blender object by its exact name."""
    lines = [
        f"obj = bpy.data.objects.get({json.dumps(object_name)})",
        "if obj is None:",
        f"    raise ValueError('Object not found: {object_name}')",
    ]
    if location_x is not None:
        lines.append(f"obj.location.x = {location_x}")
    if location_y is not None:
        lines.append(f"obj.location.y = {location_y}")
    if location_z is not None:
        lines.append(f"obj.location.z = {location_z}")
    if scale is not None:
        lines.append(f"obj.scale = ({scale}, {scale}, {scale})")

    res = send_to_blender({"type": "exec_code", "code": "\n".join(lines)})
    return json.dumps(res)


@mcp.tool()
def set_material_color(object_name: str, hex_color: str, roughness: float = 0.5) -> str:
    """Apply a Principled BSDF solid color material to an object using a hex code like #FF5500."""
    hex_clean = hex_color.lstrip("#")
    if len(hex_clean) != 6:
        return json.dumps({"status": "error", "message": "hex_color must be a 6-digit hex code like #FF5500"})

    r = int(hex_clean[0:2], 16) / 255.0
    g = int(hex_clean[2:4], 16) / 255.0
    b = int(hex_clean[4:6], 16) / 255.0

    code = f"""
obj = bpy.data.objects.get({json.dumps(object_name)})
if obj is None:
    raise ValueError('Object not found: {object_name}')
mat_name = f"MCP_{{obj.name}}"
mat = bpy.data.materials.get(mat_name) or bpy.data.materials.new(name=mat_name)
mat.use_nodes = True
bsdf = mat.node_tree.nodes.get("Principled BSDF")
if bsdf:
    bsdf.inputs["Base Color"].default_value = ({r:.4f}, {g:.4f}, {b:.4f}, 1.0)
    bsdf.inputs["Roughness"].default_value = {max(0.0, min(1.0, roughness)):.3f}
if obj.data.materials:
    obj.data.materials[0] = mat
else:
    obj.data.materials.append(mat)
"""
    res = send_to_blender({"type": "exec_code", "code": code})
    return json.dumps(res)


@mcp.tool()
def execute_bpy_snippet(code: str) -> str:
    """Run a custom Blender Python (bpy) snippet when the other tools are not enough."""
    res = send_to_blender({"type": "exec_code", "code": code})
    return json.dumps(res)

@mcp.tool()
def clear_scene() -> str:
    """Delete all existing objects in the Blender scene to start fresh."""
    code = """
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)
"""
    res = send_to_blender({"type": "exec_code", "code": code})
    return json.dumps(res)


@mcp.tool()
def add_light(kind: str = "AREA", name: str = "Light", location_x: float = 0.0, location_y: float = 0.0, location_z: float = 3.0, energy: float = 100.0, hex_color: str = "#FFFFFF", size: float = 1.0) -> str:
    """Add a light to the scene. Allowed kind values: POINT, SUN, SPOT, AREA. Energy is in watts."""
    kind_upper = kind.upper()
    if kind_upper not in {"POINT", "SUN", "SPOT", "AREA"}:
        return json.dumps({"status": "error", "message": "kind must be POINT, SUN, SPOT, or AREA"})
    hex_clean = hex_color.lstrip("#")
    r = int(hex_clean[0:2], 16) / 255.0
    g = int(hex_clean[2:4], 16) / 255.0
    b = int(hex_clean[4:6], 16) / 255.0

    code = f"""
bpy.ops.object.light_add(type={json.dumps(kind_upper)}, location=({location_x}, {location_y}, {location_z}))
light_obj = bpy.context.active_object
light_obj.name = {json.dumps(name)}
light_obj.data.energy = {energy}
light_obj.data.color = ({r:.4f}, {g:.4f}, {b:.4f})
if light_obj.data.type == 'AREA':
    light_obj.data.size = {size}
"""
    res = send_to_blender({"type": "exec_code", "code": code})
    return json.dumps(res)


@mcp.tool()
def set_camera_look_at(location_x: float, location_y: float, location_z: float, target_x: float = 0.0, target_y: float = 0.0, target_z: float = 0.5) -> str:
    """Create or move the active camera and aim it directly at a target XYZ point."""
    code = f"""
import mathutils
cam = bpy.context.scene.camera
if cam is None:
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    bpy.context.scene.camera = cam
cam.location = ({location_x}, {location_y}, {location_z})
direction = mathutils.Vector(({target_x}, {target_y}, {target_z})) - cam.location
cam.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()
"""
    res = send_to_blender({"type": "exec_code", "code": code})
    return json.dumps(res)


@mcp.tool()
def set_world_background(hex_color: str = "#111116", strength: float = 0.3) -> str:
    """Set the world sky/background color and strength for mood lighting."""
    hex_clean = hex_color.lstrip("#")
    r = int(hex_clean[0:2], 16) / 255.0
    g = int(hex_clean[2:4], 16) / 255.0
    b = int(hex_clean[4:6], 16) / 255.0

    code = f"""
world = bpy.context.scene.world
if world is None:
    world = bpy.data.worlds.new("World")
    bpy.context.scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes.get("Background")
if bg:
    bg.inputs["Color"].default_value = ({r:.4f}, {g:.4f}, {b:.4f}, 1.0)
    bg.inputs["Strength"].default_value = {strength}
"""
    res = send_to_blender({"type": "exec_code", "code": code})
    return json.dumps(res)


@mcp.tool()
def add_modifier(object_name: str, modifier_type: str = "BEVEL", smooth_shade: bool = True) -> str:
    """Apply a polish modifier (BEVEL, SUBSURF, SOLIDIFY) and optional smooth shading to an object."""
    code = f"""
obj = bpy.data.objects.get({json.dumps(object_name)})
if obj is None:
    raise ValueError('Object not found: {object_name}')
bpy.context.view_layer.objects.active = obj
mod = obj.modifiers.new(name={json.dumps(modifier_type)}, type={json.dumps(modifier_type.upper())})
if {json.dumps(modifier_type.upper())} == 'BEVEL':
    mod.width = 0.03
    mod.segments = 3
elif {json.dumps(modifier_type.upper())} == 'SUBSURF':
    mod.levels = 2
if {json.dumps(smooth_shade)} and obj.type == 'MESH':
    for poly in obj.data.polygons:
        poly.use_smooth = True
"""
    res = send_to_blender({"type": "exec_code", "code": code})
    return json.dumps(res)



@mcp.tool()
def import_3d_model(file_path: str, name: str = "HeroModel", target_height: float = 1.5) -> str:
    """Import a .glb, .gltf, or .obj file into Blender, normalize its height, and ground it at Z=0."""
    abs_path = os.path.abspath(file_path).replace("\\", "/")
    ext = os.path.splitext(abs_path)[1].lower()
    if ext in {".glb", ".gltf"}:
        import_cmd = f"bpy.ops.import_scene.gltf(filepath={json.dumps(abs_path)})"
    elif ext == ".obj":
        import_cmd = f"bpy.ops.wm.obj_import(filepath={json.dumps(abs_path)})"
    else:
        return json.dumps({"status": "error", "message": f"Unsupported format: {ext}"})

    code = f"""
import mathutils

before = set(bpy.data.objects)
{import_cmd}
new_objs = [o for o in bpy.data.objects if o not in before and o.type == 'MESH']
if not new_objs:
    raise ValueError('No mesh objects found in imported file')

bpy.context.view_layer.update()
all_corners = [o.matrix_world @ mathutils.Vector(c) for o in new_objs for c in o.bound_box]
min_z = min(v.z for v in all_corners)
max_z = max(v.z for v in all_corners)
height = max(max_z - min_z, 0.001)
scale_factor = {target_height} / height

for i, o in enumerate(new_objs):
    o.name = {json.dumps(name)} if len(new_objs) == 1 else f"{name}_{{i}}"
    o.scale = tuple(s * scale_factor for s in o.scale)

bpy.context.view_layer.update()
all_corners = [o.matrix_world @ mathutils.Vector(c) for o in new_objs for c in o.bound_box]
new_min_z = min(v.z for v in all_corners)
for o in new_objs:
    o.location.z -= new_min_z
"""
    res = send_to_blender({"type": "exec_code", "code": code})
    return json.dumps(res)

@mcp.tool()
def generate_3d_from_photo(image_path: str, name: str = "HeroModel") -> str:
    """Generate a 3D mesh from a local reference image via Hunyuan3D-2 and import it into Blender."""
    if not os.path.exists(image_path):
        return json.dumps({"status": "error", "message": f"Image not found: {image_path}"})

    try:
        client = Client(HY_URL)
        result = client.predict(
            image=handle_file(image_path),
            steps=35,
            guidance_scale=6.5,
            seed=1234,
            octree_resolution=320,
            check_box_rembg=True,
            api_name="/shape_generation",
        )
        mesh_path = result[0] if isinstance(result, (list, tuple)) else result
        if isinstance(mesh_path, dict):
            mesh_path = mesh_path.get("value") or mesh_path.get("path")
        return import_3d_model(mesh_path, name=name, target_height=1.8)
    except Exception as e:
        return json.dumps({"status": "error", "message": f"3D generation failed: {e}"})

@mcp.tool()
def save_blender_file(filepath: str = "") -> str:
    """Save the current Blender scene to disk. Leave filepath empty to save in place or create a timestamped backup."""
    if filepath:
        abs_path = os.path.abspath(filepath).replace("\\", "/")
    else:
        backup_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "saves").replace("\\", "/")
        os.makedirs(backup_dir, exist_ok=True)
        abs_path = f"{backup_dir}/mcp_checkpoint_{int(time.time())}.blend"

    code = f"""
import bpy
import os

target = {json.dumps(abs_path)}
if {json.dumps(filepath)} == "" and bpy.data.filepath:
    bpy.ops.wm.save_mainfile()
    saved_to = bpy.data.filepath
else:
    os.makedirs(os.path.dirname(target), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=target)
    saved_to = target
"""
    res = send_to_blender({"type": "exec_code", "code": code})
    return json.dumps(res)

if __name__ == "__main__":
    mcp.run()