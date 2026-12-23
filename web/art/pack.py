"""Builds the pack, the carton and the pictures on the landing page.

    blender -b --factory-startup -P web/art/pack.py -- PRINTS OUT [glb] [poster] [gap] [box] [draft]

PRINTS holds the faces saved from print.html. One unit is one centimetre.
"""

import math
import random
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

PRINTS, OUT, *JOBS = sys.argv[sys.argv.index("--") + 1 :]
DRAFT = "draft" in JOBS  # small and rough, to check a change
PRINTS, OUT = Path(PRINTS).resolve(), Path(OUT).resolve()
W, H, CORNER = 9.6, 15.4, 0.55
# Same order as print.html: left then right, top to bottom. Number 7 is the missing clause.
POCKETS = [((2.25 if i % 2 else -2.25), 5.24 - (i // 2) * 2.75) for i in range(10)]
GAP, FINE = 7, 9
HALF, REACH = 0.62, 0.78  # a pocket is a line of half-length REACH, thickened by HALF
STEPS = 11  # points around each rounded end

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
random.seed(4)


def outline(half: float, reach: float) -> list[Vector]:
    """A capsule shape seen from above, anticlockwise, always with the same number of points."""
    points = []
    for side, centre in ((-90, reach), (90, -reach)):
        for i in range(STEPS + 1):
            a = math.radians(side + 180 * i / STEPS)
            points.append(Vector((centre + half * math.cos(a), half * math.sin(a), 0)))
        for i in range(1, 6):  # along the straight side, so torn foil can bend there too
            points.append(Vector((centre * (1 - i / 3), math.copysign(half, centre), 0)))
    return points


def make(name: str, bm: bmesh.types.BMesh, material=None, smooth=True) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    if smooth:
        mesh.shade_smooth()
    thing = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(thing)
    if material:
        mesh.materials.append(material)
    return thing


def print_uv(thing: bpy.types.Object, mirrored: bool, at=(0.0, 0.0)) -> None:
    """Lay the printed sheet flat over the shape, so every piece of foil shows its own part."""
    while thing.data.uv_layers:  # a sheet made from a curve arrives with its own
        thing.data.uv_layers.remove(thing.data.uv_layers[0])
    layer = thing.data.uv_layers.new(name="UVMap")
    for loop in thing.data.loops:
        p = thing.data.vertices[loop.vertex_index].co
        u = (p.x + at[0]) / W + 0.5
        layer.data[loop.index].uv = (1 - u if mirrored else u, (p.y + at[1]) / H + 0.5)


# ---------------------------------------------------------------- materials


def shader(name: str, **inputs) -> bpy.types.Material:
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    node = next(n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    for key, value in inputs.items():
        node.inputs[key.replace("_", " ")].default_value = value
    return material


def rgb(code: str) -> tuple[float, float, float, float]:
    values = [int(code[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    return (*[v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in values], 1.0)


def picture(material, path: Path, socket="Base Color", data=False):
    nodes, links = material.node_tree.nodes, material.node_tree.links
    image = nodes.new("ShaderNodeTexImage")
    image.image = bpy.data.images.load(str(path))
    if data:
        image.image.colorspace_settings.name = "Non-Color"
    node = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    links.new(image.outputs["Color"], node.inputs[socket])
    return node


def foil(side: str) -> bpy.types.Material:
    """Bare metal where the print is white, ink where it is not, over a fine pressed grid."""
    material = shader(f"foil_{side}", Roughness=0.34, Metallic=1.0)
    node = picture(material, PRINTS / f"{side}.png")
    picture(material, PRINTS / f"{side}-mask.png", "Metallic", data=True)
    nodes, links = material.node_tree.nodes, material.node_tree.links
    where = nodes.new("ShaderNodeTexCoord")
    waves = []
    for turn in (45, -45):
        spin = nodes.new("ShaderNodeMapping")
        spin.inputs["Rotation"].default_value[2] = math.radians(turn)
        wave = nodes.new("ShaderNodeTexWave")
        wave.inputs["Scale"].default_value = 2.6
        links.new(where.outputs["Object"], spin.inputs["Vector"])
        links.new(spin.outputs["Vector"], wave.inputs["Vector"])
        waves.append(wave)
    both = nodes.new("ShaderNodeMath")
    both.operation = "MULTIPLY"
    links.new(waves[0].outputs["Fac"], both.inputs[0])
    links.new(waves[1].outputs["Fac"], both.inputs[1])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.16
    bump.inputs["Distance"].default_value = 0.03
    links.new(both.outputs["Value"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], node.inputs["Normal"])
    return material


def film() -> bpy.types.Material:
    """Thin clear plastic: you see straight through it, and its edges and curves catch the light."""
    material = bpy.data.materials.new("clear")
    material.use_nodes = True
    nodes, links = material.node_tree.nodes, material.node_tree.links
    nodes.clear()
    out, mix = nodes.new("ShaderNodeOutputMaterial"), nodes.new("ShaderNodeMixShader")
    through, shine = nodes.new("ShaderNodeBsdfTransparent"), nodes.new("ShaderNodeBsdfGlossy")
    through.inputs["Color"].default_value = (0.99, 1, 1, 1)
    shine.inputs["Roughness"].default_value = 0.05
    edge = nodes.new("ShaderNodeFresnel")
    edge.inputs["IOR"].default_value = 1.32
    links.new(edge.outputs["Fac"], mix.inputs["Fac"])
    links.new(through.outputs["BSDF"], mix.inputs[1])
    links.new(shine.outputs["BSDF"], mix.inputs[2])
    links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return material


FRONT, BACK = foil("front"), foil("back")
CLEAR = film()
RED = shader("shell_red", Base_Color=rgb("#b3154a"), Roughness=0.16, Coat_Weight=0.6)
WHITE = shader("shell_white", Base_Color=rgb("#fbe3ea"), Roughness=0.16, Coat_Weight=0.6)
GREEN = shader("shell_green", Base_Color=rgb("#0e4b36"), Roughness=0.16, Coat_Weight=0.6)


# ---------------------------------------------------------------- shapes


def dome() -> bpy.types.Object:
    """One clear blister. The second shape is the same blister after a thumb has pushed it in."""
    rings, bm = 10, bmesh.new()
    profile = [(1.13, 0.0), (1.06, 0.012), (1.015, 0.05)]  # a small lip where it meets the sheet
    for i in range(rings + 1):
        a = math.radians(90 * i / rings)
        profile.append((math.cos(a) ** 0.62, 0.06 + 0.9 * math.sin(a) ** 0.8))
    rows = []
    for size, height in profile:
        rows.append([bm.verts.new((p.x, p.y, height)) for p in outline(HALF * max(size, 0.004), REACH)])
    for low, high in zip(rows, rows[1:]):
        for i in range(len(low)):
            j = (i + 1) % len(low)
            bm.faces.new((low[i], low[j], high[j], high[i]))
    bmesh.ops.remove_doubles(bm, verts=rows[-1], dist=0.004)
    thing = make("dome", bm, CLEAR)
    thing.shape_key_add(name="Basis")
    pushed = thing.shape_key_add(name="pushed", from_mix=False)
    pushed.value = 0  # Blender 5.3 starts new shapes fully on
    for v, key in zip(thing.data.vertices, pushed.data):
        depth = max(0.0, (v.co.z - 0.2) / 0.76)
        crease = 0.1 * math.sin(v.co.x * 5.1 + v.co.y * 3.7) * depth
        key.co = (v.co.x * (1 + 0.04 * depth), v.co.y, v.co.z - 0.86 * depth * (v.co.z - 0.16) + crease)
    return thing


def capsule(top=RED, bottom=WHITE, name="capsule") -> bpy.types.Object:
    """Two shells, the red one slipped over the pale one, 2.2 cm end to end."""
    bm, around = bmesh.new(), 40

    def shell(points, slot):
        rows = [
            [
                bm.verts.new((x, r * math.cos(2 * math.pi * k / around), r * math.sin(2 * math.pi * k / around)))
                for k in range(around)
            ]
            for x, r in points
        ]
        for a, b in zip(rows, rows[1:]):
            for k in range(around):
                face = bm.faces.new((a[k], b[k], b[(k + 1) % around], a[(k + 1) % around]))
                face.material_index = slot
        bmesh.ops.remove_doubles(bm, verts=rows[0], dist=0.002)

    def end(radius, tip, sign):
        return [
            (sign * (tip - radius * (1 - math.sin(math.radians(a)))), max(radius * math.cos(math.radians(a)), 1e-4))
            for a in range(90, -1, -9)
        ]

    lip = [(0.12, 0.44), (0.1, 0.435), (0.095, 0.42), (0.095, 0.41)]
    shell(end(0.44, 1.1, 1) + lip, 0)
    shell([(x, r) for x, r in reversed([(0.2, 0.415), *reversed(end(0.415, 1.08, -1))])], 1)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    thing = make(name, bm, top)
    thing.data.materials.append(bottom)
    return thing


def sheet(name: str, material, front: bool) -> bpy.types.Object:
    """The flat sheet with ten holes in it. The holes are filled by the patches below."""
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions, curve.fill_mode = "2D", "BOTH"
    loops = [[p + Vector((x, y, 0)) for p in outline(HALF * 1.02, REACH)] for x, y in POCKETS]
    edge = []
    for cx, cy, turn in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        for i in range(9):
            a = math.radians(turn + 90 * i / 8)
            edge.append(Vector((cx * (W / 2 - CORNER) + CORNER * math.cos(a), cy * (H / 2 - CORNER) + CORNER * math.sin(a), 0)))
    for loop in [edge, *loops]:
        spline = curve.splines.new("POLY")
        spline.points.add(len(loop) - 1)
        for point, p in zip(spline.points, loop):
            point.co = (*p, 1)
        spline.use_cyclic_u = True
    holder = bpy.data.objects.new(name, curve)
    scene.collection.objects.link(holder)
    mesh = bpy.data.meshes.new_from_object(holder.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(holder)
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
    for face in bm.faces:
        if (face.normal.z > 0) != front:
            face.normal_flip()
    for v in bm.verts:
        v.co.z = 0.004 if front else -0.004
    thing = make(name, bm, None, smooth=False)
    thing.data.materials.clear()
    thing.data.materials.append(material)
    print_uv(thing, mirrored=not front)
    return thing


def patch(index: int, material, front: bool) -> bpy.types.Object:
    """The foil under one pocket, already cut into strips. The second shape is torn open."""
    x, y = POCKETS[index]
    rim, rand, rows = outline(HALF * 1.02, REACH), random.Random(index), 5
    bm, torn = bmesh.new(), []
    cuts = sorted(rand.sample(range(len(rim)), 8))
    for start, stop in zip(cuts, [*cuts[1:], cuts[0] + len(rim)]):
        lift, sway = rand.uniform(1.75, 2.75), rand.uniform(-0.3, 0.3)
        grid = []
        for k in range(start, stop + 1):
            edge = rim[k % len(rim)]
            heart = Vector((max(-REACH, min(REACH, edge.x)), 0.05 * math.sin(edge.x * 9), 0))
            inward = heart - edge
            length, way = inward.length, inward.normalized()
            ragged = 1 - 0.16 * rand.random()
            here, line = edge.copy(), []
            for r in range(rows + 1):
                flat = edge + inward * (r / rows)
                vert = bm.verts.new(flat)
                line.append(vert)
                torn.append(here.copy())
                angle = lift * min(1.0, 0.25 + 1.1 * r / rows) + sway * r / rows
                here = here + (way * math.cos(angle) + Vector((0, 0, -1)) * math.sin(angle)) * (length * ragged / rows)
            grid.append(line)
        for a, b in zip(grid, grid[1:]):
            for r in range(rows):
                bm.faces.new((a[r], b[r], b[r + 1], a[r + 1]))
    bm.verts.index_update()
    bm.normal_update()
    if (sum(face.normal.z for face in bm.faces) > 0) != front:  # they all wind the same way
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
    depth = 0.004 if front else -0.004
    for v in bm.verts:
        v.co.z = depth
    thing = make(f"patch_{'front' if front else 'back'}_{index}", bm, material)
    print_uv(thing, mirrored=not front, at=(x, y))
    thing.location = (x, y, 0)
    thing.shape_key_add(name="Basis")
    key = thing.shape_key_add(name="torn", from_mix=False)
    key.value = 0
    for point, p in zip(key.data, torn):
        point.co = p + Vector((0, 0, depth))
    return thing


def closed(index: int, material, front: bool) -> bpy.types.Object:
    x, y = POCKETS[index]
    bm = bmesh.new()
    rim = [bm.verts.new((p.x, p.y, 0.004 if front else -0.004)) for p in outline(HALF * 1.02, REACH)]
    bm.faces.new(rim if front else rim[::-1])
    thing = make("closed", bm, material, smooth=False)
    print_uv(thing, mirrored=not front, at=(x, y))
    thing.location = (x, y, 0)
    return thing


def pack(empty=(GAP,), pushed=()) -> list[bpy.types.Object]:
    """A whole pack, for the pictures."""
    things = [sheet("sheet_front", FRONT, True), sheet("sheet_back", BACK, False)]
    blister = dome()
    red, green = capsule(), capsule(GREEN, WHITE, "capsule_fine")
    for i, (x, y) in enumerate(POCKETS):
        clear = blister.copy()
        clear.data = blister.data.copy()
        clear.location = (x, y, 0.01)
        things.append(clear)
        scene.collection.objects.link(clear)
        if i in pushed:
            clear.data.shape_keys.key_blocks["pushed"].value = 1
        for front in (True, False):
            bit = (patch if i in pushed else closed)(i, FRONT if front else BACK, front)
            if i in pushed:
                bit.data.shape_keys.key_blocks["torn"].value = 1
            things.append(bit)
        if i not in empty and i not in pushed:
            pill = (green if i == FINE else red).copy()
            pill.location = (x, y, 0.47)
            pill.rotation_euler = (random.uniform(0, 6), 0, math.pi * (i % 3 == 1) + random.uniform(-0.03, 0.03))
            scene.collection.objects.link(pill)
            things.append(pill)
    for source in (blister, red, green):
        bpy.data.objects.remove(source)
    return things


def carton() -> list[bpy.types.Object]:
    """The box lying on its back, open at the top end."""
    lid = shader("lid", Roughness=0.38, Coat_Weight=0.25)
    picture(lid, PRINTS / "lid.png")
    side = shader("side", Roughness=0.38, Coat_Weight=0.25)
    picture(side, PRINTS / "edge.png")
    inner = shader("board", Base_Color=rgb("#dfe8e3"), Roughness=0.9)
    w, h, d = 10.4, 16.64, 2.6
    things = []

    def panel(name, corners, material, uv=((0, 0), (1, 0), (1, 1), (0, 1))):
        bm = bmesh.new()
        face = bm.faces.new([bm.verts.new(c) for c in corners])
        layer = bm.loops.layers.uv.new("UVMap")
        for loop, at in zip(face.loops, uv):
            loop[layer].uv = at
        thing = make(name, bm, material, smooth=False)
        thing.data.materials.append(inner)
        thick = thing.modifiers.new("board", "SOLIDIFY")
        thick.thickness, thick.offset = 0.05, -1
        thick.material_offset, thick.material_offset_rim = 1, 1
        things.append(thing)

    a, b, t = w / 2, h / 2, d
    panel("lid", [(-a, -b, t), (a, -b, t), (a, b, t), (-a, b, t)], lid)
    panel("base", [(-a, b, 0), (a, b, 0), (a, -b, 0), (-a, -b, 0)], side)
    panel("right", [(a, -b, 0), (a, b, 0), (a, b, t), (a, -b, t)], side, ((1, 0), (1, 1), (0, 1), (0, 0)))
    panel("left", [(-a, b, 0), (-a, -b, 0), (-a, -b, t), (-a, b, t)], side, ((0, 1), (0, 0), (1, 0), (1, 1)))
    panel("foot", [(a, -b, 0), (a, -b, t), (-a, -b, t), (-a, -b, 0)], side, ((0, 0), (0.2, 0), (0.2, 0.2), (0, 0.2)))
    square = ((0, 0), (0.2, 0), (0.2, 0.2), (0, 0.2))
    out, up = b + d, 0.35  # the end flap, folded back flat behind the pack
    panel("flap", [(-a, b, 0), (a, b, 0), (a - 0.1, out, 0.1), (-a + 0.1, out, 0.1)], side, square)
    panel("tuck", [(-a + 0.1, out, 0.1), (a - 0.1, out, 0.1), (a - 0.7, out + 0.8, up), (-a + 0.7, out + 0.8, up)], side, square)
    return things


# ---------------------------------------------------------------- pictures


def group(things, name) -> bpy.types.Object:
    holder = bpy.data.objects.new(name, None)
    scene.collection.objects.link(holder)
    for thing in things:
        thing.parent = holder
    return holder


def light(at, size, power, aim=(0, 0, 0), colour=(1, 1, 1)):
    data = bpy.data.lights.new("light", "AREA")
    data.shape, data.size, data.size_y, data.energy, data.color = "RECTANGLE", *size, power, colour
    thing = bpy.data.objects.new("light", data)
    thing.location = at
    thing.rotation_euler = (Vector(aim) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(thing)


def camera(at, aim, lens, focus=None, stop=2.8, roll=0.0):
    data = bpy.data.cameras.new("camera")
    data.lens, data.clip_end = lens, 500
    thing = bpy.data.objects.new("camera", data)
    turn = (Vector(aim) - Vector(at)).to_track_quat("-Z", "Y").to_matrix().to_4x4()
    thing.matrix_world = Matrix.Translation(at) @ turn @ Matrix.Rotation(roll, 4, "Z")
    if focus:
        data.dof.use_dof, data.dof.aperture_fstop = True, stop
        data.dof.focus_distance = (Vector(focus) - Vector(at)).length
    scene.collection.objects.link(thing)
    scene.camera = thing


def world(colour, strength):
    scene.world = bpy.data.worlds.new("world")
    scene.world.use_nodes = True
    node = next(n for n in scene.world.node_tree.nodes if n.type == "BACKGROUND")
    node.inputs["Color"].default_value, node.inputs["Strength"].default_value = colour, strength


def render(name, size, samples, clear=False):
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = kind
            prefs.get_devices()
            for device in prefs.devices:
                device.use = device.type == kind
            scene.cycles.device = "GPU"
            break
        except TypeError:
            continue
    scene.cycles.samples, scene.cycles.use_denoising = 24 if DRAFT else samples, True
    scene.render.resolution_percentage = 40 if DRAFT else 100
    scene.cycles.transparent_max_bounces, scene.cycles.max_bounces = 16, 14
    scene.render.resolution_x, scene.render.resolution_y = size
    scene.render.film_transparent = clear
    scene.view_settings.view_transform = "Standard"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA" if clear else "RGB"
    scene.render.filepath = str(OUT / f"{name}.png")
    bpy.ops.render.render(write_still=True)
    print("rendered", name)


def wipe():
    for thing in list(bpy.data.objects):
        bpy.data.objects.remove(thing)


def ground(colour, catcher=False):
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=300)
    thing = make("ground", bm, shader("ground", Base_Color=rgb(colour), Roughness=0.75), smooth=False)
    thing.is_shadow_catcher = catcher
    return thing


if "glb" in JOBS:
    dome()
    capsule()
    sheet("sheet", FRONT, True)
    for i in range(10):
        patch(i, FRONT, True)  # the page draws both sides of the same foil
    # The page paints its own print and lighting, so the file carries shapes only.
    for mesh in bpy.data.meshes:
        for slot in range(len(mesh.materials)):
            name = mesh.materials[slot].name
            mesh.materials[slot] = bpy.data.materials.get(f"plain_{name}") or bpy.data.materials.new(f"plain_{name}")
    bpy.ops.export_scene.gltf(
        filepath=str(OUT / "pack.glb"), export_format="GLB", export_morph=True, export_morph_normal=True,
        export_animations=False, export_yup=False, export_image_format="NONE",
    )
    wipe()

if "poster" in JOBS:
    holder = group(pack(), "pack")
    holder.rotation_euler = (math.radians(-24), math.radians(-20), math.radians(-14))
    world(rgb("#f1d3dd"), 0.6)
    light((-13, 9, 17), (4, 20), 1150)
    light((15, 3, 12), (2, 18), 620)
    light((2, 17, 12), (12, 3), 420)
    light((0, -16, 9), (18, 3), 260, colour=(1, 0.8, 0.87))
    camera((0, 0, 44), (0, 0, 0), 85)
    render("poster", (1300, 1700), 160, clear=True)
    wipe()

if "gap" in JOBS:
    holder = group(pack(), "pack")
    x, y = POCKETS[GAP]
    ground("#f3b9cb").location.z = -0.6
    world(rgb("#f1d3dd"), 0.6)
    light((x - 9, y + 7, 7), (3, 8), 330, (x, y, 0))
    light((x + 9, y + 4, 4), (1, 9), 170, (x, y, 0))
    light((x, y - 9, 7), (10, 1.5), 90, (x, y, 0), (1, 0.85, 0.9))
    camera((x + 3.4, y - 7.4, 5.4), (x - 0.75, y + 0.1, 0.1), 60, focus=(x, y - 0.35, 0.35), stop=0.35)
    render("gap", (2200, 1240), 220)
    wipe()

if "box" in JOBS:
    box = group(carton(), "carton")
    inside = group(pack(empty=(GAP, 2), pushed=(2,)), "pack")
    inside.location = (0.1, 7.4, 1.0)
    inside.rotation_euler = (math.radians(-2.5), 0, math.radians(2.5))
    everything = group([box, inside], "all")
    everything.rotation_euler[2] = math.radians(-32)
    loose = capsule(name="loose")
    loose.location, loose.rotation_euler = (-3.6, 11.5, 0.44), (0.6, 0, math.radians(38))
    ground("#f3b9cb", catcher=True)
    world(rgb("#fbe3ea"), 0.62)
    light((-16, 14, 22), (9, 9), 2700)
    light((18, 8, 10), (2, 16), 500)
    camera((0, -31, 41), (1.6, 1.6, 0.6), 64)
    render("box", (2200, 1700), 200, clear=True)
    wipe()
