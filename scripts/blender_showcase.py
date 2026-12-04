"""10-second showcase video of a finished model (runs INSIDE Blender).

    blender --background --factory-startup --python blender_showcase.py -- --dir <character folder>

Opens <dir>/blender/<slug>.blend (made by blender_build.py) and animates, at 24 fps:
  0.0 - 2.8 s  summon:  a trading card rises from a magic circle, a pillar of light, the character grows out of it
  2.8 - 4.5 s  idle:    breathing, looking around, a slow aura ring
  4.5 - 7.0 s  attack:  wind-up, lunge, weapon swing with an energy slash, impact shockwave, camera shake
  7.0 - 10 s   destroy: hit flash, stagger, collapse, the parts shatter into sparks
Writes <dir>/blender/<slug>_showcase.mp4 (+ a contact sheet of key frames).
Works with or without a rig (--rig in blender_build.py); with a rig the limbs move too.
"""
import argparse
import colorsys
import json
import math
import random
import sys
import time
import warnings
from pathlib import Path

import bpy
from mathutils import Euler, Matrix, Vector

warnings.filterwarnings('ignore', category=DeprecationWarning)
sys.path.insert(0, str(Path(__file__).resolve().parent))
from bhelpers import hex_to_linear  # noqa: E402

FPS = 24
T_SUMMON, T_IDLE, T_ATTACK, T_DEATH, T_END = 1, 68, 108, 170, 240


def parse():
    argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', required=True)
    ap.add_argument('--engine', default='cycles', choices=['cycles', 'eevee'])
    ap.add_argument('--samples', type=int, default=12)
    ap.add_argument('--width', type=int, default=960)
    ap.add_argument('--height', type=int, default=540)
    ap.add_argument('--frames', default='', help='only render these frames as PNG, e.g. 30,60,130 (preview)')
    ap.add_argument('--color', default='', help='effect colour hex (default: most saturated palette colour)')
    ap.add_argument('--seed', type=int, default=7)
    return ap.parse_args(argv)


def log(*a):
    print('[showcase]', *a, flush=True)


# ------------------------------------------------------------------ small helpers
def kf(owner, path, frame, value=None, index=-1):
    if value is not None:
        setattr(owner, path, value)
    owner.keyframe_insert(path, frame=frame, index=index)


def sock_kf(sock, frame, value):
    sock.default_value = value
    sock.keyframe_insert('default_value', frame=frame)


def link(ob, col):
    col.objects.link(ob)
    return ob


def glow_mat(name, color, strength=4.0):
    """Emission mixed with transparency. Returns (material, fade socket: 0 = invisible, 1 = visible, strength socket)."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    em = nt.nodes.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = (*color, 1)
    em.inputs['Strength'].default_value = strength
    tr = nt.nodes.new('ShaderNodeBsdfTransparent')
    mx = nt.nodes.new('ShaderNodeMixShader')
    nt.links.new(tr.outputs[0], mx.inputs[1])
    nt.links.new(em.outputs[0], mx.inputs[2])
    nt.links.new(mx.outputs[0], out.inputs['Surface'])
    if hasattr(m, 'surface_render_method'):
        m.surface_render_method = 'BLENDED'
    return m, mx.inputs['Fac'], em.inputs['Strength']


def solid_mat(name, color, rough=0.5, metal=0.0, emit=None, emit_strength=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    b.inputs['Base Color'].default_value = (*color, 1)
    b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal
    if emit:
        b.inputs['Emission Color'].default_value = (*emit, 1)
        b.inputs['Emission Strength'].default_value = emit_strength
    return m, b


def prim_torus(name, r, tube, mat, col, arc=math.tau, seg=64, radial=10):
    import bmesh
    bm = bmesh.new()
    full = arc >= math.tau - 1e-6
    nu = seg if full else seg + 1
    grid = []
    for i in range(nu):
        u = arc * i / seg
        grid.append([bm.verts.new(((r + tube * math.cos(v)) * math.cos(u), (r + tube * math.cos(v)) * math.sin(u),
                                   tube * math.sin(v))) for v in (math.tau * j / radial for j in range(radial))])
    for i in range(seg):
        i2 = (i + 1) % nu if full else i + 1
        for j in range(radial):
            bm.faces.new((grid[i][j], grid[i2][j], grid[i2][(j + 1) % radial], grid[i][(j + 1) % radial]))
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    me.materials.append(mat)
    return link(bpy.data.objects.new(name, me), col)


def prim_mesh(name, kind, mat, col, **kw):
    import bmesh
    bm = bmesh.new()
    if kind == 'ico':
        bmesh.ops.create_icosphere(bm, subdivisions=kw.get('sub', 1), radius=kw.get('r', 1))
    elif kind == 'uv':
        bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=16, radius=kw.get('r', 1))
    elif kind == 'cyl':
        bmesh.ops.create_cone(bm, cap_ends=False, segments=kw.get('seg', 48), radius1=kw['r1'], radius2=kw['r2'], depth=kw['h'])
        bmesh.ops.translate(bm, vec=(0, 0, kw['h'] / 2), verts=bm.verts)
    elif kind == 'plane':
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=0.5)
        bmesh.ops.scale(bm, vec=(kw['w'], kw['h'], 1), verts=bm.verts)
    elif kind == 'box':
        bmesh.ops.create_cube(bm, size=1)
        bmesh.ops.scale(bm, vec=kw['size'], verts=bm.verts)
    me = bpy.data.meshes.new(name)
    if kind == 'plane':  # UVs for the card art
        uv = bm.loops.layers.uv.new()
        for f in bm.faces:
            for lp in f.loops:
                lp[uv].uv = (lp.vert.co.x / kw['w'] + 0.5, lp.vert.co.y / kw['h'] + 0.5)
    bm.to_mesh(me)
    bm.free()
    if kind in ('uv', 'cyl'):
        for p in me.polygons:
            p.use_smooth = True
    me.materials.append(mat)
    return link(bpy.data.objects.new(name, me), col)


def effect_color(spec, override):
    if override:
        return hex_to_linear(override), override
    best, best_hex = None, '#7fd0ff'
    for k, v in (spec.get('palette') or {}).items():
        if not isinstance(v, str) or not v.startswith('#'):
            continue
        h = v.lstrip('#')
        r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
        hh, ll, ss = colorsys.rgb_to_hls(r, g, b)
        score = ss * (1 - abs(ll - 0.55)) + (0.3 if k in ('accent', 'ember', 'crystal', 'magic', 'glow', 'element') else 0)
        if best is None or score > best:
            best, best_hex = score, v
    return hex_to_linear(best_hex), best_hex


# ------------------------------------------------------------------ scene
def prepare_character():
    meshes = [o for o in bpy.data.objects if o.type == 'MESH' and o.name not in ('Outline',)]
    arm = bpy.data.objects.get('Rig')
    for col_name in ('References', 'Cameras', 'Lights'):
        c = bpy.data.collections.get(col_name)
        if c:
            for o in list(c.objects):
                bpy.data.objects.remove(o, do_unlink=True)
            bpy.data.collections.remove(c)
    lo = Vector((1e9,) * 3)
    hi = Vector((-1e9,) * 3)
    for o in meshes:
        for v in o.data.vertices:
            w = o.matrix_world @ v.co
            lo = Vector(map(min, lo, w))
            hi = Vector(map(max, hi, w))
    # origin of every part -> its own centre, so parts can spin and shrink when shattering
    for o in meshes:
        c = sum((v.co for v in o.data.vertices), Vector()) / max(len(o.data.vertices), 1)
        o.data.transform(Matrix.Translation(-c))
        o.location = o.location + c
    if arm is None:   # no rig: one empty carries the whole body
        arm = bpy.data.objects.new('Body', None)
        bpy.context.scene.collection.objects.link(arm)
        for o in meshes:
            o.parent = arm
    return meshes, arm, lo, hi


def pose(arm, bone, frame, rot):
    if arm.type != 'ARMATURE' or bone not in arm.pose.bones:
        return
    pb = arm.pose.bones[bone]
    pb.rotation_mode = 'XYZ'
    pb.rotation_euler = Euler([math.radians(a) for a in rot])
    pb.keyframe_insert('rotation_euler', frame=frame)


def body_kf(arm, frame, loc=(0, 0, 0), rot=(0, 0, 0), scale=1.0):
    arm.location = loc
    arm.rotation_euler = [math.radians(a) for a in rot]
    arm.scale = (scale,) * 3
    for p in ('location', 'rotation_euler', 'scale'):
        arm.keyframe_insert(p, frame=frame)


def build(a):
    d = Path(a.dir).resolve()
    spec = json.loads((d / 'spec.json').read_text(encoding='utf-8'))
    slug = spec.get('slug') or d.name
    blend = d / 'blender' / f'{slug}.blend'
    if not blend.exists():
        raise SystemExit(f'Once modeli kur: {blend} yok (run_blender.py --dir ... --rig)')
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    sc = bpy.context.scene
    random.seed(a.seed)
    meshes, arm, lo, hi = prepare_character()
    H = hi.z - lo.z
    W = max(hi.x - lo.x, 0.4)
    ecol, ehex = effect_color(spec, a.color)
    log(f'{slug}: {len(meshes)} parca, boy {H:.2f} m, rig: {arm.type == "ARMATURE"}, efekt rengi {ehex}')
    fx = bpy.data.collections.new('FX')
    sc.collection.children.link(fx)
    sc.frame_start, sc.frame_end = 1, T_END
    sc.render.fps = FPS

    # ---------------- stage: ground, world, lights, camera
    gm, _ = solid_mat('Ground', (0.008, 0.008, 0.014), rough=0.55)
    g = prim_mesh('Ground', 'plane', gm, fx, w=400, h=400)
    w = bpy.data.worlds.new('World')
    sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes.get('Background')
    bg.inputs['Color'].default_value = (0.002, 0.002, 0.006, 1)
    bg.inputs['Strength'].default_value = 1.0

    def light(name, kind, loc, energy, color=(1, 1, 1), size=1.0, target=(0, 0, 0.5)):
        ld = bpy.data.lights.new(name, kind)
        ld.energy = energy
        ld.color = color
        if kind == 'AREA':
            ld.size = size
        elif kind == 'POINT':
            ld.shadow_soft_size = size
        ob = link(bpy.data.objects.new(name, ld), fx)
        ob.location = loc
        dv = Vector(target) - Vector(loc)
        ob.rotation_euler = dv.to_track_quat('-Z', 'Y').to_euler()
        return ob
    key = light('Key', 'AREA', (H * 1.2, -H * 1.6, H * 1.6), 130 * H * H, size=H, target=(0, 0, H * 0.5))
    light('Rim', 'AREA', (-H * 1.0, H * 1.4, H * 1.3), 200 * H * H, color=tuple(0.5 + 0.5 * c for c in ecol), size=H)
    light('Fill', 'AREA', (-H * 1.6, -H * 1.0, H * 0.6), 40 * H * H, color=(0.6, 0.7, 1.0), size=H)
    fxl = light('FXLight', 'POINT', (0, -H * 0.35, H * 0.4), 0, color=ecol, size=0.3)
    hitl = light('HitLight', 'POINT', (0, -H * 0.5, H * 0.6), 0, color=(1.0, 0.12, 0.08), size=0.3)

    cd = bpy.data.cameras.new('ShowCam')
    cd.lens = 40
    cam = link(bpy.data.objects.new('ShowCam', cd), fx)
    sc.camera = cam
    target = Vector((0, 0, H * 0.5))

    def cam_kf(frame, pos, shake=0.0):
        p = Vector(pos) + Vector((random.uniform(-1, 1), 0, random.uniform(-1, 1))) * shake
        cam.location = p
        cam.rotation_euler = (target - p).to_track_quat('-Z', 'Y').to_euler()
        cam.keyframe_insert('location', frame=frame)
        cam.keyframe_insert('rotation_euler', frame=frame)
    dist = H * 3.4
    base = Vector((dist * 0.42, -dist, H * 0.62))
    cam_kf(1, base + Vector((0, -H * 0.6, H * 0.5)))
    cam_kf(T_IDLE - 10, base)
    cam_kf(T_ATTACK, base + Vector((-H * 0.15, H * 0.15, 0)))
    for i, f in enumerate(range(134, 150, 2)):          # impact shake
        cam_kf(f, base + Vector((-H * 0.15, H * 0.15, 0)), shake=H * 0.03 * (1 - i / 8))
    cam_kf(T_DEATH, base + Vector((-H * 0.1, H * 0.25, 0)))
    cam_kf(T_DEATH + 4, base + Vector((-H * 0.1, H * 0.25, 0)), shake=H * 0.025)
    cam_kf(T_DEATH + 8, base + Vector((-H * 0.1, H * 0.25, 0)))
    cam_kf(T_END, base + Vector((H * 0.2, -H * 0.3, H * 0.15)))

    # ---------------- magic circle
    circ = []
    for i, (r, t) in enumerate(((0.95, 0.012), (0.8, 0.008), (0.5, 0.01))):
        m, fade, stren = glow_mat(f'CircleMat{i}', ecol, 3)
        o = prim_torus(f'Circle{i}', r * W * 1.2, t * H, m, fx)
        o.location = (0, 0, 0.005)
        o.scale = (1, 1, 0.2)
        circ.append((o, fade))
    m, fade, _ = glow_mat('RuneMat', ecol, 3)
    runes = []
    for k in range(2):           # hexagram: two triangles of thin bars
        for j in range(3):
            a0 = math.pi / 2 + k * math.pi + j * math.tau / 3
            a1 = a0 + math.tau / 3
            R = 0.8 * W * 1.2
            p0 = Vector((math.cos(a0) * R, math.sin(a0) * R, 0.006))
            p1 = Vector((math.cos(a1) * R, math.sin(a1) * R, 0.006))
            bar = prim_mesh(f'Rune{k}{j}', 'box', m, fx, size=((p1 - p0).length, 0.01 * H, 0.002))
            bar.location = (p0 + p1) / 2
            bar.rotation_euler = (0, 0, math.atan2(p1.y - p0.y, p1.x - p0.x))
            runes.append(bar)
    circ.append((None, fade))
    rune_root = bpy.data.objects.new('CircleSpin', None)
    link(rune_root, fx)
    for o, _ in circ[:-1]:
        o.parent = rune_root
    for b in runes:
        b.parent = rune_root
    kf(rune_root, 'rotation_euler', 1, (0, 0, 0))
    kf(rune_root, 'rotation_euler', T_IDLE + 10, (0, 0, math.radians(200)))
    for _, f in circ:
        sock_kf(f, 1, 0.0)
        sock_kf(f, 10, 1.0)
        sock_kf(f, 52, 1.0)
        sock_kf(f, T_IDLE + 6, 0.0)

    # ---------------- the card (original design: dark frame, gold border, art window, name)
    ch = H * 0.62
    cw = ch * 0.69
    card = bpy.data.objects.new('Card', None)
    link(card, fx)
    fm, _ = solid_mat('CardFrame', (0.05, 0.04, 0.09), rough=0.35, emit=ecol, emit_strength=0.0)
    gold, gold_b = solid_mat('CardGold', hex_to_linear('#d8a531'), rough=0.3, metal=0.9)
    body_o = prim_mesh('CardBody', 'box', fm, fx, size=(cw, ch, 0.01 * H))
    border = prim_mesh('CardBorder', 'box', gold, fx, size=(cw * 1.035, ch * 1.025, 0.008 * H))
    art_img = None
    for cand in (d / 'renders' / f'{slug}_front.png', d / 'blender' / 'renders' / f'{slug}_front.png'):
        if cand.exists():
            art_img = bpy.data.images.load(str(cand))
            break
    am, ab = solid_mat('CardArt', (0.5, 0.5, 0.5), rough=0.6)
    if art_img:
        tex = am.node_tree.nodes.new('ShaderNodeTexImage')
        tex.image = art_img
        am.node_tree.links.new(tex.outputs['Color'], ab.inputs['Base Color'])
        am.node_tree.links.new(tex.outputs['Color'], ab.inputs['Emission Color'])
        ab.inputs['Emission Strength'].default_value = 0.35
    art = prim_mesh('CardArt', 'plane', am, fx, w=cw * 0.84, h=cw * 0.84 * 1.25 * 0.82)
    art.location = (0, ch * 0.06, 0.0056 * H)   # card front = local +Z (faces the camera once stood up)
    plate_m, _ = solid_mat('CardPlate', (0.12, 0.1, 0.16), rough=0.5)
    for nm, y, hgt in (('NamePlate', ch * 0.43, ch * 0.075), ('TextBox', -ch * 0.39, ch * 0.13)):
        p = prim_mesh(nm, 'box', plate_m, fx, size=(cw * 0.86, hgt, 0.002 * H))
        p.location = (0, y, 0.0056 * H)
    tc = bpy.data.curves.new('CardName', 'FONT')
    tc.body = spec.get('name', slug)
    tc.align_x, tc.align_y = 'CENTER', 'CENTER'
    tc.size = ch * 0.045
    tm, _ = solid_mat('CardText', (0.95, 0.9, 0.75), rough=0.4)
    tc.materials.append(tm)
    txt = link(bpy.data.objects.new('CardName', tc), fx)
    txt.location = (0, ch * 0.43, 0.0075 * H)
    st = bpy.data.curves.new('CardSub', 'FONT')
    st.body = (spec.get('style') or '')[:38]
    st.align_x, st.align_y = 'CENTER', 'CENTER'
    st.size = ch * 0.03
    st.materials.append(tm)
    sub = link(bpy.data.objects.new('CardSub', st), fx)
    sub.location = (0, -ch * 0.39, 0.0075 * H)
    for o in (body_o, border, art, txt, sub) + tuple(bpy.data.objects[n] for n in ('NamePlate', 'TextBox')):
        o.parent = card
    # lies face-down on the circle, rises, turns to the camera, then flies into the pillar and vanishes
    cam_dir = (Vector((base.x, base.y, 0))).normalized()
    yaw = math.atan2(cam_dir.x, -cam_dir.y)
    kf(card, 'location', 1, (0, 0, 0.02))
    kf(card, 'rotation_euler', 1, (0, 0, yaw))
    kf(card, 'scale', 1, (0.6, 0.6, 0.6))
    kf(card, 'location', 22, (0, -H * 0.05, H * 0.55))
    kf(card, 'rotation_euler', 22, (math.radians(90), 0, yaw + math.radians(360)))
    kf(card, 'scale', 22, (1, 1, 1))
    kf(card, 'location', 36, (0, -H * 0.05, H * 0.6))
    kf(card, 'rotation_euler', 36, (math.radians(90), 0, yaw + math.radians(360)))
    kf(card, 'scale', 36, (1, 1, 1))
    kf(card, 'scale', 44, (1.15, 1.15, 1.15))
    kf(card, 'location', 44, (0, -H * 0.05, H * 0.62))
    kf(card, 'scale', 50, (0.001, 0.001, 0.001))
    kf(card, 'location', 50, (0, 0, H * 0.7))
    sock_kf(next(n for n in fm.node_tree.nodes if n.type == 'BSDF_PRINCIPLED').inputs['Emission Strength'], 30, 0.0)
    sock_kf(next(n for n in fm.node_tree.nodes if n.type == 'BSDF_PRINCIPLED').inputs['Emission Strength'], 46, 25.0)

    # ---------------- pillar of light + flash
    pm, pfade, pstr = glow_mat('PillarMat', ecol, 2.5)
    pillar = prim_mesh('Pillar', 'cyl', pm, fx, r1=W * 0.55, r2=W * 0.35, h=H * 4)
    kf(pillar, 'scale', 36, (0.2, 0.2, 0.0))
    kf(pillar, 'scale', 44, (1, 1, 1))
    kf(pillar, 'scale', 62, (1.3, 1.3, 1))
    sock_kf(pfade, 36, 0.0)
    sock_kf(pfade, 40, 0.55)
    sock_kf(pfade, 52, 0.45)
    sock_kf(pfade, 64, 0.0)
    kf(fxl.data, 'energy', 30, 0)
    kf(fxl.data, 'energy', 46, 350 * H * H)
    kf(fxl.data, 'energy', 66, 60 * H * H)
    kf(fxl.data, 'energy', T_ATTACK, 0)

    # ---------------- character: grows out of the pillar, then idle / attack / death
    body_kf(arm, 1, (0, 0, 0), (0, 0, 0), 0.001)
    body_kf(arm, 44, (0, 0, H * 0.25), (0, 0, -40), 0.001)
    body_kf(arm, 54, (0, 0, H * 0.05), (0, 0, 10), 1.08)
    body_kf(arm, 62, (0, 0, 0), (0, 0, 0), 1.0)
    # idle: breathing
    for i, f in enumerate(range(62, T_ATTACK + 1, 12)):
        body_kf(arm, f, (0, 0, (H * 0.012) * (i % 2)), (0, 0, 4 * math.sin(i)), 1.0)
    rig = arm.type == 'ARMATURE'
    idle_pose = {'upper_arm.L': (0, 0, 0), 'upper_arm.R': (0, 0, 0), 'forearm.R': (0, 0, 0), 'forearm.L': (0, 0, 0),
                 'chest': (0, 0, 0), 'head': (0, 0, 0), 'thigh.L': (0, 0, 0), 'thigh.R': (0, 0, 0),
                 'shin.L': (0, 0, 0), 'shin.R': (0, 0, 0), 'hips': (0, 0, 0)}
    for b, r in idle_pose.items():
        pose(arm, b, 1, r)
        pose(arm, b, 62, r)
    pose(arm, 'head', 78, (0, 0, 18))
    pose(arm, 'head', 94, (0, 0, -15))
    pose(arm, 'chest', 86, (4, 0, 0))
    for b in ('upper_arm.L', 'upper_arm.R'):
        pose(arm, b, 86, (-6, 0, 0))
    for b, r in idle_pose.items():
        pose(arm, b, T_ATTACK, r)

    # attack: wind-up 108-126, strike 126-138, recover 150-166
    body_kf(arm, 126, (0, H * 0.04, 0), (0, 0, 25), 1.0)
    pose(arm, 'upper_arm.R', 126, (-150, 0, 0))     # raise weapon arm back over the head
    pose(arm, 'forearm.R', 126, (-40, 0, 0))
    pose(arm, 'chest', 126, (0, 0, 20))
    pose(arm, 'upper_arm.L', 126, (-30, 0, 0))
    pose(arm, 'thigh.R', 126, (0, 0, 0))
    body_kf(arm, 134, (0, -H * 0.35, -H * 0.03), (0, 0, -20), 1.0)
    pose(arm, 'upper_arm.R', 134, (-35, 0, 0))      # swing down and forward
    pose(arm, 'forearm.R', 134, (-10, 0, 0))
    pose(arm, 'chest', 134, (15, 0, -15))
    pose(arm, 'thigh.R', 134, (-35, 0, 0))
    pose(arm, 'shin.R', 134, (40, 0, 0))
    pose(arm, 'thigh.L', 134, (25, 0, 0))
    body_kf(arm, 150, (0, -H * 0.38, -H * 0.03), (0, 0, -20), 1.0)
    for b in ('upper_arm.R', 'forearm.R', 'chest', 'thigh.R', 'shin.R', 'thigh.L', 'upper_arm.L'):
        pose(arm, b, 150, tuple(arm.pose.bones[b].rotation_euler[i] * 180 / math.pi for i in range(3)) if rig and b in arm.pose.bones else (0, 0, 0))
    body_kf(arm, 166, (0, 0, 0), (0, 0, 0), 1.0)
    for b, r in idle_pose.items():
        pose(arm, b, 166, r)

    # slash arc + impact
    sm, sfade, sstr = glow_mat('SlashMat', ecol, 5)
    slash = prim_torus('Slash', H * 0.42, H * 0.018, sm, fx, arc=math.radians(150), seg=48)
    slash.scale = (1, 1, 0.25)
    sl_root = bpy.data.objects.new('SlashPivot', None)
    link(sl_root, fx)
    slash.parent = sl_root
    sl_root.location = (-W * 0.15, -H * 0.55, H * 0.55)
    kf(sl_root, 'rotation_euler', 127, (math.radians(90), math.radians(-60), math.radians(10)))
    kf(sl_root, 'rotation_euler', 140, (math.radians(90), math.radians(-200), math.radians(10)))
    sock_kf(sfade, 127, 0.0)
    sock_kf(sfade, 129, 1.0)
    sock_kf(sfade, 138, 0.9)
    sock_kf(sfade, 146, 0.0)
    wm_, wfade, _ = glow_mat('ShockMat', ecol, 4)
    shock = prim_torus('Shock', H * 0.2, H * 0.015, wm_, fx)
    shock.location = (0, -H * 0.85, 0.02)
    kf(shock, 'scale', 135, (0.1, 0.1, 0.1))
    kf(shock, 'scale', 152, (4.0, 4.0, 1.0))
    sock_kf(wfade, 134, 0.0)
    sock_kf(wfade, 136, 1.0)
    sock_kf(wfade, 152, 0.0)
    kf(fxl.data, 'energy', 133, 0)
    kf(fxl.data, 'energy', 136, 500 * H * H)
    kf(fxl.data, 'energy', 150, 0)
    fxl.location = (0, -H * 0.7, H * 0.5)

    # death: hit 172, stagger, collapse 190-204, shatter 204-230
    kf(hitl.data, 'energy', T_DEATH, 0)
    kf(hitl.data, 'energy', T_DEATH + 3, 700 * H * H)
    kf(hitl.data, 'energy', T_DEATH + 14, 100 * H * H)
    kf(hitl.data, 'energy', 204, 300 * H * H)
    kf(hitl.data, 'energy', 214, 900 * H * H)
    kf(hitl.data, 'energy', T_END, 0)
    hm, hfade, _ = glow_mat('HitFlash', (1.0, 0.15, 0.08), 5)
    hit = prim_mesh('HitBurst', 'uv', hm, fx, r=H * 0.1)
    hit.location = (0, -H * 0.15, H * 0.62)
    kf(hit, 'scale', T_DEATH, (0.1, 0.1, 0.1))
    kf(hit, 'scale', T_DEATH + 6, (1.5, 1.5, 1.5))
    sock_kf(hfade, T_DEATH, 0.0)
    sock_kf(hfade, T_DEATH + 2, 0.6)
    sock_kf(hfade, T_DEATH + 8, 0.0)
    body_kf(arm, T_DEATH, (0, 0, 0), (0, 0, 0), 1.0)
    body_kf(arm, T_DEATH + 6, (0, H * 0.12, 0), (-12, 0, 6), 1.0)
    pose(arm, 'chest', T_DEATH, (0, 0, 0))
    pose(arm, 'chest', T_DEATH + 6, (-20, 0, 0))
    pose(arm, 'head', T_DEATH + 6, (-25, 0, 0))
    for b, r in (('upper_arm.L', (25, 0, 0)), ('upper_arm.R', (25, 0, 0))):
        pose(arm, b, T_DEATH, (0, 0, 0))
        pose(arm, b, T_DEATH + 6, r)
    body_kf(arm, 190, (0, H * 0.16, 0), (-6, 0, -4), 1.0)
    body_kf(arm, 204, (0, H * 0.12, -H * 0.22), (25, 0, 0), 1.0)    # knees give way, slump forward
    pose(arm, 'thigh.L', 190, (0, 0, 0))
    pose(arm, 'thigh.R', 190, (0, 0, 0))
    pose(arm, 'shin.L', 190, (0, 0, 0))
    pose(arm, 'shin.R', 190, (0, 0, 0))
    pose(arm, 'thigh.L', 204, (-60, 0, 0))
    pose(arm, 'thigh.R', 204, (-50, 0, 0))
    pose(arm, 'shin.L', 204, (90, 0, 0))
    pose(arm, 'shin.R', 204, (80, 0, 0))
    pose(arm, 'chest', 204, (30, 0, 0))
    pose(arm, 'head', 204, (30, 0, 0))

    # shatter: every part flies outward, spins and shrinks
    center = Vector((0, H * 0.12, H * 0.35))
    for o in meshes:
        bpy.context.view_layer.update()
        o.keyframe_insert('location', frame=206)
        o.keyframe_insert('rotation_euler', frame=206)
        o.keyframe_insert('scale', frame=206)
        dirv = (o.location - Vector((0, 0, H * 0.45)))
        dirv.z += H * 0.3
        dirv = dirv.normalized() * H * random.uniform(0.35, 0.8)
        start = random.randint(206, 214)
        o.keyframe_insert('location', frame=start)
        o.keyframe_insert('scale', frame=start)
        o.location = o.location + dirv
        o.rotation_euler = [random.uniform(-4, 4) for _ in range(3)]
        o.scale = (0.001,) * 3
        end = start + random.randint(14, 22)
        for p in ('location', 'rotation_euler', 'scale'):
            o.keyframe_insert(p, frame=end)

    # sparks: summon burst, impact burst and the shatter burst
    spm, spfade, _ = glow_mat('SparkMat', ecol, 6)
    rm, rfade, _ = glow_mat('ShatterSpark', (1.0, 0.35, 0.15), 6)
    spark_mesh = prim_mesh('SparkProto', 'ico', spm, fx, r=H * 0.012, sub=1).data
    spark_mesh2 = spark_mesh.copy()
    spark_mesh2.materials[0] = rm
    bpy.data.objects.remove(bpy.data.objects['SparkProto'], do_unlink=True)

    def burst(n, f0, origin, speed, mesh, up=0.5, life=(14, 26)):
        for i in range(n):
            o = link(bpy.data.objects.new(f'Spark{f0}_{i}', mesh), fx)
            dv = Vector((random.uniform(-1, 1), random.uniform(-1, 1), random.uniform(-0.2, 1) + up)).normalized()
            s = random.uniform(0.6, 1.6)
            f1 = f0 + random.randint(*life)
            o.location = origin
            o.scale = (0.001,) * 3
            o.keyframe_insert('location', frame=f0 - 1)
            o.keyframe_insert('scale', frame=f0 - 1)
            o.scale = (s,) * 3
            o.keyframe_insert('scale', frame=f0)
            o.location = Vector(origin) + dv * speed * random.uniform(0.5, 1.2) + Vector((0, 0, -H * 0.15))
            o.scale = (0.001,) * 3
            o.keyframe_insert('location', frame=f1)
            o.keyframe_insert('scale', frame=f1)
    burst(40, 44, (0, 0, H * 0.4), H * 1.1, spark_mesh, up=0.9)
    burst(24, 136, (-W * 0.1, -H * 0.75, H * 0.35), H * 0.7, spark_mesh, up=0.3)
    burst(60, 206, (0, H * 0.12, H * 0.3), H * 1.0, spark_mesh2, up=0.6, life=(16, 30))

    # gentle ease for all keys; quick cuts stay quick because keys are close together
    for o in bpy.data.objects:
        ad = o.animation_data
        if ad and ad.action:
            for fc in getattr(ad.action, 'fcurves', []):
                for k in fc.keyframe_points:
                    k.interpolation = 'BEZIER'
    return sc, d, slug


def render(sc, a, d, slug):
    eng = 'CYCLES'
    if a.engine == 'eevee':
        for e in ('BLENDER_EEVEE_NEXT', 'BLENDER_EEVEE'):
            try:
                sc.render.engine = e
                eng = e
                break
            except TypeError:
                continue
    sc.render.engine = eng
    if eng == 'CYCLES':
        sc.cycles.device = 'CPU'
        sc.cycles.samples = a.samples
        sc.cycles.use_denoising = True
        sc.cycles.max_bounces = 4
        sc.cycles.transparent_max_bounces = 16
    else:
        try:
            sc.eevee.use_bloom = True
        except AttributeError:
            pass
    sc.view_settings.view_transform = 'AgX' if 'AgX' in [v.identifier for v in sc.view_settings.bl_rna.properties['view_transform'].enum_items] else 'Filmic'
    sc.view_settings.look = 'None'
    sc.render.resolution_x, sc.render.resolution_y = a.width, a.height
    sc.render.resolution_percentage = 100
    sc.render.film_transparent = False
    out = d / 'blender'
    if a.frames:
        sc.render.image_settings.file_format = 'PNG'
        for f in [int(x) for x in a.frames.split(',') if x.strip()]:
            sc.frame_set(f)
            sc.render.filepath = str(out / 'preview' / f'{slug}_f{f:03d}.png')
            bpy.ops.render.render(write_still=True)
            log('kare', f, '->', sc.render.filepath)
        return
    ims = sc.render.image_settings
    if hasattr(ims, 'media_type'):
        ims.media_type = 'VIDEO'
    ims.file_format = 'FFMPEG'
    ff = sc.render.ffmpeg
    ff.format = 'MPEG4'
    ff.codec = 'H264'
    ff.constant_rate_factor = 'HIGH'
    ff.ffmpeg_preset = 'GOOD'
    ff.audio_codec = 'NONE'
    sc.render.filepath = str(out / f'{slug}_showcase.mp4')
    t = time.time()
    bpy.ops.render.render(animation=True)
    log(f'video ({T_END} kare, {time.time() - t:.0f}s) -> {sc.render.filepath}')


def main():
    a = parse()
    sc, d, slug = build(a)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(d / 'blender' / f'{slug}_showcase.blend'), copy=True)
    render(sc, a, d, slug)
    log('BITTI')


if __name__ == '__main__':
    main()
