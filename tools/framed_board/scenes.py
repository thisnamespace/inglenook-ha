"""The framed board's wood and its iron hook, in Blender. `python scenes.py` makes them all,
or name the ones you want: rail post plank hook."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "../real_things"))
from lib import *  # noqa: E402,F403


def wood(name, light, dark, along, rough=.5, bump=.25, seed=0.0, coat=.15):
    """Grain that runs along x or y: long streaks, with a slower wave through them."""
    m = mat(name, light, rough, 0, Coat_Weight=coat, Coat_Roughness=.35)
    n, l = m.node_tree.nodes, m.node_tree.links
    b = n["Principled BSDF"]
    c, s = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeMapping")
    s.inputs["Location"].default_value = (seed, seed * 1.7, seed * .6)
    s.inputs["Scale"].default_value = (.55, 15, 6) if along == "x" else (15, .55, 6)
    l.new(c.outputs["Object"], s.inputs["Vector"])
    def noise(scale, detail, bend):
        t = n.new("ShaderNodeTexNoise")
        for key, value in (("Scale", scale), ("Detail", detail), ("Roughness", .62), ("Distortion", bend)): t.inputs[key].default_value = value
        l.new(s.outputs[0], t.inputs["Vector"]); return t
    broad, fine = noise(1.6, 4, .9), noise(9, 8, .3)
    both = n.new("ShaderNodeMix"); both.data_type = "FLOAT"; both.inputs[0].default_value = .45
    l.new(broad.outputs[0], both.inputs[2]); l.new(fine.outputs[0], both.inputs[3])
    r = n.new("ShaderNodeValToRGB"); r.color_ramp.elements[0].position, r.color_ramp.elements[1].position = .36, .64
    r.color_ramp.elements[0].color, r.color_ramp.elements[1].color = (*dark, 1), (*light, 1)
    l.new(both.outputs[0], r.inputs[0]); l.new(r.outputs[0], b.inputs["Base Color"])
    u = n.new("ShaderNodeBump"); u.inputs["Strength"].default_value = bump; u.inputs["Distance"].default_value = .01
    l.new(both.outputs[0], u.inputs["Height"]); l.new(u.outputs[0], b.inputs["Normal"])
    return m


def bar(w, h, deep, material, round_=.05, at=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(at[0], at[1], deep / 2 + at[2]))
    o = bpy.context.object
    o.scale = (w, h, deep); bpy.ops.object.transform_apply(scale=True)
    b = o.modifiers.new("b", "BEVEL"); b.width = round_; b.segments = 6
    o.data.materials.append(material)
    return smooth(o)


def daylight(sc, power=3.4):
    """The same light all the way along. A window near one end leaves the other dark."""
    for o in [o for o in bpy.data.objects if o.type == "LIGHT"]: bpy.data.objects.remove(o)
    d = bpy.data.lights.new("s", "SUN"); d.energy = power; d.angle = .25; d.color = (1, .96, .9)
    o = bpy.data.objects.new("s", d); bpy.context.collection.objects.link(o)
    o.rotation_euler = Vector((.45, -.62, -.9)).to_track_quat("-Z", "Y").to_euler()


OAK, OAK_DARK = (.36, .19, .082), (.15, .066, .024)


def rail(along):
    # Long enough that it never shows the same grain twice across a TV
    size = (2560, 88) if along == "x" else (88, 1440)
    sc = scene(*size, 48, 1 if along == "x" else size[1] / size[0])
    sc.camera.data.ortho_scale = size[0] / 88 if along == "x" else size[1] / 88
    daylight(sc)
    long = max(size) / 88 + 2
    bar(*((long, .92) if along == "x" else (.92, long)), .3, wood("oak", OAK, OAK_DARK, along, seed=3 if along == "x" else 8), .1)
    return sc


def plank():
    # Painted boards. The gap between them is where the light doesn't get to
    sc = scene(2560, 340, 64, 1)
    sc.camera.data.ortho_scale = 2560 / 340
    daylight(sc, 4.6)
    bar(40, 2, .01, mat("gap", (.12, .1, .08), .9), .001)
    for number, (y, h) in enumerate(((.33, .33), (-.005, .33), (-.34, .33))):
        bar(12, h - .006, .06, wood(f"paint{number}", (.78, .745, .67), (.62, .575, .49), "x", .62, .16, seed=4 + number * 5, coat=.05), .008, (0, y, 0))
    return sc


def hook():
    sc = scene(300, 400, 128, 1.34)
    catcher()
    iron = mat("iron", (.018, .018, .02), .38, .85, Coat_Weight=.25, Coat_Roughness=.25)
    shine = mat("screw", (.09, .09, .095), .3, 1)
    bar(.13, .5, .045, iron, .022, (0, .26, 0))
    for y in (.44, .13):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=.028, location=(0, y, .045)); o = bpy.context.object; o.scale.z = .5; o.data.materials.append(shine); smooth(o)
    def bent(points, thick):
        c = bpy.data.curves.new("c", "CURVE"); c.dimensions = "3D"; c.bevel_depth = thick; c.bevel_resolution = 10; c.resolution_u = 24
        s = c.splines.new("BEZIER"); s.bezier_points.add(len(points) - 1)
        for p, at in zip(s.bezier_points, points): p.co = at; p.handle_left_type = p.handle_right_type = "AUTO"
        o = bpy.data.objects.new("c", c); bpy.context.collection.objects.link(o); c.materials.append(iron)
        bpy.ops.mesh.primitive_uv_sphere_add(radius=thick * 1.75, location=points[-1]); e = bpy.context.object; e.data.materials.append(iron); smooth(e)
    bent([(0, .07, .04), (0, -.12, .06), (.0, -.33, .15), (0, -.42, .29), (0, -.33, .42), (0, -.2, .45)], .036)
    bent([(0, .3, .05), (0, .24, .18), (0, .3, .32), (0, .4, .37)], .032)
    # Seen a little from the side, or a hook looks like a stick
    sc.camera.location = (-7, 0, 16); sc.camera.rotation_euler = (0, -math.atan2(7, 16), 0); sc.camera.data.shift_x = .04
    return sc


ALL = {"rail": lambda: rail("x"), "post": lambda: rail("y"), "plank": plank, "hook": hook}
if __name__ == "__main__":
    for name in sys.argv[1:] or ALL:
        save(ALL[name](), str(Path(__file__).parent / f"renders/{name}.png"))
