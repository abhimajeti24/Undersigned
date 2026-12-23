"""The closing picture of the landing page: the lease's last lines, not signed yet.

Two steps, because Blender has no PDF reader:

    python -X utf8 web/art/unsigned.py            draws page two as a picture, starts Blender, saves the pictures
    blender -b --python web/art/unsigned.py       (started by the first step)
"""

import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = Path(os.environ.get("UNSIGNED_WORK", tempfile.gettempdir()))
PAGE, RENDER = WORK / "unsigned-page.png", WORK / "unsigned.png"
FONT = (
    ROOT
    / "web/node_modules/@fontsource/special-gothic-condensed-one/files/special-gothic-condensed-one-latin-400-normal.woff2"
)
W, H = 2.1, 2.97  # A4 in decimetres, as in Lease.tsx
LINE = H * (0.5 - 0.875)  # where the tenant signs


def outside():
    import io

    from PIL import Image

    sys.path.insert(0, str(ROOT / "src"))
    from contracts.pdf import render_page

    lease = (ROOT / "web/public/sample/lease-v1.pdf").read_bytes()
    Image.open(io.BytesIO(render_page(lease, 1, width=4200))).convert("RGB").save(PAGE)
    blender = os.environ.get("BLENDER_EXE", "blender")
    subprocess.run(
        [blender, "-b", "--factory-startup", "--python-exit-code", "1", "--python", __file__],
        check=True,
    )
    picture = Image.open(RENDER)
    for name, size in (("unsigned", picture.size), ("unsigned-phone", (860, 817))):
        small = picture.resize(size, Image.LANCZOS)
        small.save(ROOT / f"web/src/landing/{name}.webp", quality=84, method=6, alpha_quality=85)


def inside():
    import bpy
    from mathutils import Vector

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    def rgb(code):
        parts = [int(code[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        return (*(((c + 0.055) / 1.055) ** 2.4 if c > 0.04 else c / 12.92 for c in parts), 1)

    def material(name, colour, rough, metal=0.0, picture=None):
        made = bpy.data.materials.new(name)
        made.use_nodes = True
        nodes, links = made.node_tree.nodes, made.node_tree.links
        surface = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
        surface.inputs["Base Color"].default_value = rgb(colour)
        surface.inputs["Roughness"].default_value = rough
        surface.inputs["Metallic"].default_value = metal
        if picture:
            image = nodes.new("ShaderNodeTexImage")
            image.image = bpy.data.images.load(str(picture))
            image.interpolation = "Cubic"
            links.new(image.outputs["Color"], surface.inputs["Base Color"])
        return made

    def add(name, vertices, faces, look, parent=None, smooth=False):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(vertices, [], faces)
        mesh.materials.append(look)
        if smooth:
            mesh.shade_smooth()
        thing = bpy.data.objects.new(name, mesh)
        thing.parent = parent
        scene.collection.objects.link(thing)
        return thing

    desk = bpy.data.objects.new("lease", None)
    desk.rotation_euler.z = 0.15
    scene.collection.objects.link(desk)

    def sheet(name, look, lift, turn=0.0, at=(0, 0)):
        """Paper that does not lie quite flat. One corner is up, as on the first picture of the page."""
        across, down = 60, 84
        points, uvs = [], []
        for j in range(down + 1):
            for i in range(across + 1):
                x, y = i / across, j / down  # y runs down the page
                corner = max(0, (1 - x) * 0.6 + y - 1.33)
                wave = 0.012 * math.sin(y * 6 + x * 2.4) * (0.4 + y)
                points.append(
                    ((x - 0.5) * W, (0.5 - y) * H, lift + 0.014 + wave + corner * corner * 1.1)
                )
                uvs.append((x, 1 - y))
        row = across + 1
        faces = [
            (j * row + i, (j + 1) * row + i, (j + 1) * row + i + 1, j * row + i + 1)
            for j in range(down)
            for i in range(across)
        ]
        paper = add(name, points, faces, look, desk, smooth=True)
        layer = paper.data.uv_layers.new()
        for loop in paper.data.loops:
            layer.data[loop.index].uv = uvs[loop.vertex_index]
        paper.modifiers.new("thick", "SOLIDIFY").thickness = 0.003
        paper.rotation_euler.z = turn
        paper.location.xy = at
        return paper

    blank = material("blank", "#fbfcfd", 0.85)
    sheet("page three", blank, 0.0, -0.05, (0.07, -0.03))
    sheet("page two", material("print", "#ffffff", 0.85, picture=PAGE), 0.022)

    # The red flag, stuck on the edge of the page at the line for the tenant.
    red, white = material("red", "#c22a1a", 0.8), material("white", "#fcfdfe", 0.6)
    flag = bpy.data.objects.new("flag", None)
    flag.parent, flag.location, flag.rotation_euler.z = (
        desk,
        (W / 2 - 0.27, LINE + 0.01, 0.062),
        0.035,
    )
    scene.collection.objects.link(flag)
    long, tall, steps = 1.02, 0.25, 24
    points = [(0, 0, 0)]
    for i in range(steps + 1):
        x = 0.12 + (long - 0.12) * i / steps
        up = 0.06 * (x / long) ** 2
        points += [(x, tall / 2, up), (x, -tall / 2, up)]
    faces = [(0, 2, 1)] + [(2 * i + 1, 2 * i + 2, 2 * i + 4, 2 * i + 3) for i in range(steps)]
    ribbon = add("ribbon", points, faces, red, flag, smooth=True)
    ribbon.modifiers.new("thick", "SOLIDIFY").thickness = 0.003
    words = bpy.data.curves.new("words", "FONT")
    words.body, words.size = "SIGN HERE", 0.205
    words.font = bpy.data.fonts.load(str(FONT))
    words.align_y = "CENTER"
    words.materials.append(white)
    text = bpy.data.objects.new("words", words)
    text.parent, text.location = flag, (0.2, 0, 0.004)
    scene.collection.objects.link(text)
    # The letters follow the bend of the flag.
    bpy.context.view_layer.update()
    mesh = bpy.data.meshes.new_from_object(
        text.evaluated_get(bpy.context.evaluated_depsgraph_get())
    )
    for vertex in mesh.vertices:
        vertex.co.z += 0.06 * ((vertex.co.x + 0.2) / long) ** 2
    letters = bpy.data.objects.new("letters", mesh)
    letters.parent, letters.location = flag, text.location
    scene.collection.objects.link(letters)
    bpy.data.objects.remove(text)

    # The pen, turned on a lathe: tip, grip, barrel, end. Lengths in decimetres.
    ink, steel = material("ink", "#18213a", 0.32), material("steel", "#d5dae2", 0.22, 1.0)
    pen = bpy.data.objects.new("pen", None)
    scene.collection.objects.link(pen)

    def turned(name, outline, look):
        around = 64
        points = [
            (x, r * math.cos(2 * math.pi * k / around), r * math.sin(2 * math.pi * k / around))
            for x, r in outline
            for k in range(around)
        ]
        faces = [
            (
                i * around + k,
                i * around + (k + 1) % around,
                (i + 1) * around + (k + 1) % around,
                (i + 1) * around + k,
            )
            for i in range(len(outline) - 1)
            for k in range(around)
        ]
        part = add(name, points, faces, look, pen, smooth=True)
        part.data.set_sharp_from_angle(angle=math.radians(35))

    R = 0.05
    turned(
        "tip",
        [
            (0, 0.0005),
            (0.004, 0.004),
            (0.022, 0.0055),
            (0.024, 0.011),
            (0.12, 0.03),
            (0.17, 0.037),
            (0.172, 0.036),
        ],
        steel,
    )
    turned(
        "barrel",
        [
            (0.17, 0.034),
            (0.174, 0.039),
            (0.3, 0.047),
            (0.42, R),
            (1.36, R),
            (1.385, 0.047),
            (1.4, 0.04),
            (1.402, 0.0005),
        ],
        ink,
    )
    turned("ring", [(0.87, R), (0.872, 0.0535), (0.898, 0.0535), (0.9, R)], steel)
    clip = add(
        "clip",
        [(x, y, z) for x in (0.93, 1.33) for y in (-0.014, 0.014) for z in (R + 0.012, R + 0.02)]
        + [(x, y, z) for x in (1.3, 1.33) for y in (-0.014, 0.014) for z in (R - 0.01, R + 0.02)],
        [
            f
            for o in (0, 8)
            for f in [
                (o, o + 1, o + 3, o + 2),
                (o + 4, o + 6, o + 7, o + 5),
                (o, o + 4, o + 5, o + 1),
                (o + 2, o + 3, o + 7, o + 6),
                (o, o + 2, o + 6, o + 4),
                (o + 1, o + 5, o + 7, o + 3),
            ]
        ],
        steel,
        pen,
    )
    bevel = clip.modifiers.new("soft", "BEVEL")
    bevel.width, bevel.segments = 0.003, 3
    pen.parent = desk
    pen.location = (-0.02, LINE - 0.075, 0.115)
    pen.rotation_euler = (0.55, 0.012, -0.5)

    # What the page itself is: only the shadow is kept.
    ground = add(
        "ground", [(-20, -20, 0), (20, -20, 0), (20, 20, 0), (-20, 20, 0)], [(0, 1, 2, 3)], blank
    )
    ground.is_shadow_catcher = True

    light = bpy.data.lights.new("window", "AREA")
    light.energy, light.size, light.color = 1200, 5.0, (1.0, 0.985, 0.96)
    window = bpy.data.objects.new("window", light)
    window.location = (-6, 7, 11)
    window.rotation_euler = (
        (Vector((0, -1, 0)) - window.location).to_track_quat("-Z", "Y").to_euler()
    )
    scene.collection.objects.link(window)
    world = bpy.data.worlds.new("room")
    world.use_nodes = True
    back = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    back.inputs["Color"].default_value, back.inputs["Strength"].default_value = (
        (0.93, 0.96, 1, 1),
        0.62,
    )
    scene.world = world

    lens = bpy.data.cameras.new("camera")
    lens.lens, lens.sensor_width = 72, 36
    camera = bpy.data.objects.new("camera", lens)
    middle = Vector((0.455, -0.745, 0))
    camera.location = middle + Vector((0.0, -3.5, 5.2))
    camera.rotation_euler = (middle - camera.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(camera)
    scene.camera = camera

    render = scene.render
    render.engine = "CYCLES"
    scene.cycles.samples = int(os.environ.get("UNSIGNED_SAMPLES", "64"))
    scene.cycles.use_denoising = True
    render.film_transparent = True
    render.resolution_x, render.resolution_y = 2000, 1900
    render.resolution_percentage = int(os.environ.get("UNSIGNED_SIZE", "100"))
    scene.view_settings.view_transform = "Standard"
    render.image_settings.file_format = "PNG"
    render.image_settings.color_mode = "RGBA"
    render.filepath = str(RENDER)
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    if (
        "bpy" in sys.modules
        or Path(sys.executable).stem.lower() == "blender"
        or "--python" in sys.argv
    ):
        inside()
    else:
        outside()
