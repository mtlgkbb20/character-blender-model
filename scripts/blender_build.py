"""Build a character in Blender from a turnaround folder and export it.

Runs INSIDE Blender (or a Python that has the `bpy` module):

    blender --background --factory-startup --python blender_build.py -- --dir <character folder>

Use scripts/run_blender.py instead of calling this directly: it finds Blender for you.

Reads   <dir>/spec.json, <dir>/model.py  (build_character(H, spec)), <dir>/renders/*.png (optional)
Writes  <dir>/blender/<slug>.blend  .glb  .fbx  .obj(+.mtl)
        <dir>/blender/renders/<slug>_<view>.png      same 5 angles as the turnaround
        <dir>/blender/renders/<slug>_compare.png     top row: turnaround reference, bottom row: Blender
"""
import argparse
import json
import math
import os
import sys
import time
import traceback
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

import warnings
warnings.filterwarnings('ignore', category=DeprecationWarning)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bhelpers  # noqa: E402
import rig as rigmod  # noqa: E402

VIEWS = ['front', 'side', 'back', 'rear34', 'top']
LABEL = {'front': 'On', 'side': 'Yan (sol profil)', 'back': 'Arka', 'rear34': 'Arka profil', 'top': 'Ust'}
S2 = math.sqrt(0.5)
# Direction from the character to the camera, in Blender space (character faces -Y, its left is +X).
DIRS = {'front': (0, -1, 0), 'back': (0, 1, 0), 'side': (1, 0, 0), 'rear34': (S2, S2, 0), 'top': (0, 0, 1)}


def parse():
    argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', required=True)
    ap.add_argument('--model', default='model.py')
    ap.add_argument('--rig', action='store_true', help='add a humanoid armature and skin the parts to it')
    ap.add_argument('--no-render', action='store_true')
    ap.add_argument('--no-export', action='store_true')
    ap.add_argument('--engine', default='cycles', choices=['cycles', 'eevee', 'workbench'])
    ap.add_argument('--samples', type=int, default=24)
    ap.add_argument('--size', type=int, default=640, help='render height in px (width = 0.8 x height)')
    ap.add_argument('--outline', type=float, default=None, help='outline width in m (0 = off)')
    return ap.parse_args(argv)


def log(*a):
    print('[blender-model]', *a, flush=True)


# ------------------------------------------------------------------ scene
def build(d: Path, spec, model_file: Path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    col = bpy.data.collections.new('Character')
    bpy.context.scene.collection.children.link(col)
    H = bhelpers.Helpers(spec, col)
    ns = {'__name__': 'model', '__file__': str(model_file)}
    code = model_file.read_text(encoding='utf-8')
    exec(compile(code, str(model_file), 'exec'), ns)
    if 'build_character' not in ns:
        raise SystemExit('model.py icinde build_character(H, spec) tanimli olmali.')
    ns['build_character'](H, spec)
    meshes = bhelpers.bake_all(col)
    if not meshes:
        raise SystemExit('build_character hic mesh uretmedi.')
    joints = ns['rig_joints'](spec) if 'rig_joints' in ns else None
    return col, meshes, joints


def bbox(objs):
    lo = Vector((1e9,) * 3)
    hi = Vector((-1e9,) * 3)
    for o in objs:
        for c in o.bound_box:
            w = o.matrix_world @ Vector(c)
            lo = Vector(map(min, lo, w))
            hi = Vector(map(max, hi, w))
    return lo, hi


def framing(objs):
    lo, hi = bbox(objs)
    center, size = (lo + hi) / 2, hi - lo
    R = max(size) * 0.5 * 1.12          # same rule as the three.js turnaround viewer
    R_top = max(size.x, size.y) * 0.5 * 1.25
    return center, R, R_top


def look_matrix(pos, center, up):
    z = (pos - center).normalized()
    x = Vector(up).cross(z).normalized()
    y = z.cross(x)
    m = Matrix((x, y, z)).transposed().to_4x4()
    m.translation = pos
    return m


def view_axes(v):
    """(depth dir toward camera, screen right, screen up) in Blender space."""
    d = Vector(DIRS[v]).normalized()
    up = Vector((0, 1, 0)) if v == 'top' else Vector((0, 0, 1))
    right = up.cross(d).normalized()
    return d, right, d.cross(right)


def content_bbox(path):
    """Pixel bbox (x0, x1, y0, y1 from the top-left, W, H) of everything that is not background."""
    import numpy as np
    img = bpy.data.images.load(str(path))
    W, Hh = img.size
    a = np.empty(W * Hh * 4, dtype=np.float32)
    img.pixels.foreach_get(a)
    bpy.data.images.remove(img)
    a = a.reshape(Hh, W, 4)[::-1, :, :3]            # flip to top-left origin
    bg = np.median(np.concatenate([a[:4, :, :].reshape(-1, 3), a[:, :4, :].reshape(-1, 3)]), axis=0)
    mask = np.abs(a - bg).max(axis=2) > 0.12        # ignores the faint ground disc
    ys, xs = np.nonzero(mask)
    if len(xs) < 50:
        return None
    return float(xs.min()), float(xs.max() + 1), float(ys.min()), float(ys.max() + 1), W, Hh


def add_cameras(objs, refs, aspect=0.8):
    """One ortho camera per view. With a reference PNG the camera copies its framing exactly
    (scale + offset from the drawn character's pixel bbox), so renders line up pixel for pixel."""
    center, R, R_top = framing(objs)
    pts = [o.matrix_world @ vv.co for o in objs for vv in o.data.vertices]
    cams, frames = {}, {}
    col = bpy.data.collections.new('Cameras')
    bpy.context.scene.collection.children.link(col)
    for v in VIEWS:
        d, right, up = view_axes(v)
        cd = bpy.data.cameras.new('Cam_' + v)
        cd.type = 'ORTHO'
        cd.clip_start, cd.clip_end = 0.01, 100
        cam = bpy.data.objects.new('Cam_' + v, cd)
        col.objects.link(cam)
        cb = refs.get(v)
        if cb:
            x0, x1, y0, y1, W, Hh = cb
            us = [p.dot(right) for p in pts]
            ws = [p.dot(up) for p in pts]
            u0, u1, w0, w1 = min(us), max(us), min(ws), max(ws)
            s = (w1 - w0) / (y1 - y0) if v != 'top' else max((w1 - w0) / (y1 - y0), (u1 - u0) / (x1 - x0))
            cu = (u0 + u1) / 2 + (W / 2 - (x0 + x1) / 2) * s
            cw = (w0 + w1) / 2 - (Hh / 2 - (y0 + y1) / 2) * s
            c = right * cu + up * cw + d * center.dot(d)
            cd.ortho_scale = s * max(W, Hh)
            frames[v] = (c, s * Hh)
        else:
            c = center
            half_h = R_top if v == 'top' else R
            cd.ortho_scale = 2 * max(half_h, half_h * aspect)
            frames[v] = (c, 2 * half_h)
        cam.matrix_world = look_matrix(c + d * 20, c, up)
        cams[v] = cam
    return cams, frames


def add_references(d: Path, slug, frames):
    """Turnaround PNGs as reference image empties, visible in Blender's front/right/back/top views."""
    rdir = d / 'renders'
    col = None
    for v in ('front', 'back', 'side', 'top'):
        p = rdir / f'{slug}_{v}.png'
        if not p.exists():
            continue
        if col is None:
            col = bpy.data.collections.new('References')
            bpy.context.scene.collection.children.link(col)
        img = bpy.data.images.load(str(p))
        img.pack()                      # keep the .blend self-contained
        e = bpy.data.objects.new('REF_' + v, None)
        e.empty_display_type = 'IMAGE'
        e.data = img
        c, height = frames[v]
        dvec, right, up = view_axes(v)
        e.empty_display_size = height * max(img.size) / img.size[1]   # larger side spans display size
        e.matrix_world = look_matrix(c - dvec * 1.5, c - dvec * 3, up)  # behind the model, facing the camera
        e.empty_image_depth = 'BACK'
        e.empty_image_side = 'FRONT'
        e.show_empty_image_only_axis_aligned = True
        e.use_empty_image_alpha = True
        e.color[3] = 0.6
        e.hide_select = True
        e.hide_render = True
        col.objects.link(e)
    return col


# ------------------------------------------------------------------ export
def export_all(out: Path, slug, has_rig):
    out.mkdir(parents=True, exist_ok=True)
    sel = [o for o in bpy.data.objects if o.type in ('MESH', 'ARMATURE')]
    for o in bpy.data.objects:
        o.select_set(o in sel)
    done = []
    try:
        bpy.ops.export_scene.gltf(filepath=str(out / f'{slug}.glb'), export_format='GLB',
                                  use_selection=True, export_apply=True, export_yup=True)
        done.append('glb')
    except Exception as e:   # noqa: BLE001
        log('glb export hatasi:', e)
    try:
        bpy.ops.export_scene.fbx(filepath=str(out / f'{slug}.fbx'), use_selection=True,
                                 use_mesh_modifiers=True, add_leaf_bones=False,
                                 object_types={'MESH', 'ARMATURE'}, apply_scale_options='FBX_SCALE_ALL')
        done.append('fbx')
    except Exception as e:   # noqa: BLE001
        log('fbx export hatasi:', e)
    try:
        bpy.ops.wm.obj_export(filepath=str(out / f'{slug}.obj'), export_selected_objects=True,
                              apply_modifiers=True, export_materials=True)
        done.append('obj')
    except Exception as e:   # noqa: BLE001
        log('obj export hatasi:', e)
    return done


# ------------------------------------------------------------------ render
def setup_render(spec, engine, samples, size):
    sc = bpy.context.scene
    r = spec.get('render') or {}
    bg = bhelpers.hex_to_linear(r.get('background', '#eceef1'))
    eng = {'cycles': 'CYCLES', 'workbench': 'BLENDER_WORKBENCH'}.get(engine)
    if engine == 'eevee':
        eng = 'BLENDER_EEVEE'
        try:
            sc.render.engine = 'BLENDER_EEVEE_NEXT'   # Blender 4.2 - 4.5
            eng = 'BLENDER_EEVEE_NEXT'
        except TypeError:
            pass
    sc.render.engine = eng
    if eng == 'CYCLES':
        sc.cycles.device = 'CPU'
        sc.cycles.samples = samples
        sc.cycles.use_denoising = True
        sc.cycles.max_bounces = 4
    sc.view_settings.view_transform = 'Standard'
    sc.render.resolution_y = size
    sc.render.resolution_x = int(round(size * 0.8))
    sc.render.film_transparent = False
    sc.render.image_settings.file_format = 'PNG'

    # world: flat background colour for camera rays, soft grey ambient for lighting
    w = bpy.data.worlds.new('World')
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputWorld')
    lp = nt.nodes.new('ShaderNodeLightPath')
    amb = nt.nodes.new('ShaderNodeBackground')
    amb.inputs['Color'].default_value = (0.62, 0.64, 0.7, 1)
    amb.inputs['Strength'].default_value = 0.9
    cam = nt.nodes.new('ShaderNodeBackground')
    cam.inputs['Color'].default_value = (*bg, 1)
    mix = nt.nodes.new('ShaderNodeMixShader')
    nt.links.new(lp.outputs['Is Camera Ray'], mix.inputs['Fac'])
    nt.links.new(amb.outputs[0], mix.inputs[1])
    nt.links.new(cam.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs['Surface'])
    if eng == 'BLENDER_WORKBENCH':
        sh = sc.display.shading
        sh.light, sh.color_type = 'STUDIO', 'MATERIAL'
        sh.show_object_outline = True
        sh.background_type = 'WORLD'

    lcol = bpy.data.collections.new('Lights')
    sc.collection.children.link(lcol)
    for name, d3, e in (('Key', (2, -3, 4), 3.2), ('Fill', (-3, 2, 2), 1.2), ('Rim', (0, 4, 3), 1.4)):
        ld = bpy.data.lights.new(name, 'SUN')
        ld.energy = e
        ld.angle = math.radians(8)
        lo = bpy.data.objects.new(name, ld)
        lo.matrix_world = look_matrix(Vector(d3) * 5, Vector((0, 0, 0)), (0, 0, 1))
        lcol.objects.link(lo)



def add_outlines(spec, outline_w, meshes):
    """Inverted-hull outline for the renders only (added after export/save so it never ends up in the files)."""
    r = spec.get('render') or {}
    eng = bpy.context.scene.render.engine
    if outline_w is None:
        outline_w = r.get('outlineWidth', 0.006) if r.get('outline', r.get('style', 'toon') == 'toon') else 0.0
    if outline_w > 0 and eng != 'BLENDER_WORKBENCH':
        om = bpy.data.materials.new('Outline')
        om.use_nodes = True
        nt = om.node_tree
        nt.nodes.clear()
        o = nt.nodes.new('ShaderNodeOutputMaterial')
        geo = nt.nodes.new('ShaderNodeNewGeometry')
        em = nt.nodes.new('ShaderNodeEmission')
        em.inputs['Color'].default_value = (*bhelpers.hex_to_linear(r.get('outlineColor', '#14161c')), 1)
        tr = nt.nodes.new('ShaderNodeBsdfTransparent')
        mx = nt.nodes.new('ShaderNodeMixShader')
        # transparent for back faces AND for every non-camera ray, so the shell never casts shadows
        lp = nt.nodes.new('ShaderNodeLightPath')
        inv = nt.nodes.new('ShaderNodeMath')
        inv.operation = 'SUBTRACT'
        inv.inputs[0].default_value = 1.0
        nt.links.new(lp.outputs['Is Camera Ray'], inv.inputs[1])
        mxv = nt.nodes.new('ShaderNodeMath')
        mxv.operation = 'MAXIMUM'
        nt.links.new(geo.outputs['Backfacing'], mxv.inputs[0])
        nt.links.new(inv.outputs[0], mxv.inputs[1])
        nt.links.new(mxv.outputs[0], mx.inputs['Fac'])
        nt.links.new(em.outputs[0], mx.inputs[1])
        nt.links.new(tr.outputs[0], mx.inputs[2])
        nt.links.new(mx.outputs[0], o.inputs['Surface'])
        om.use_backface_culling = False
        for ob in meshes:
            if any(m and m.get('no_outline') for m in ob.data.materials):
                continue
            ob.data.materials.append(om)
            sol = ob.modifiers.new('Outline', 'SOLIDIFY')
            sol.thickness = outline_w
            sol.offset = 1
            sol.use_flip_normals = True
            sol.use_rim = False
            sol.material_offset = len(ob.data.materials) - 1
            sol.show_viewport = False


def render_views(cams, out: Path, slug):
    out.mkdir(parents=True, exist_ok=True)
    sc = bpy.context.scene
    files = {}
    for v, cam in cams.items():
        sc.camera = cam
        p = out / f'{slug}_{v}.png'
        sc.render.filepath = str(p)
        t = time.time()
        bpy.ops.render.render(write_still=True)
        log(f'render {v}: {time.time() - t:.1f}s -> {p}')
        files[v] = p
    return files


def _load_rgba(path, w, h):
    import numpy as np
    img = bpy.data.images.load(str(path))
    if img.size[0] != w or img.size[1] != h:
        # fit inside w x h keeping aspect, pad with white
        sx, sy = img.size
        k = min(w / sx, h / sy)
        img.scale(max(1, int(sx * k)), max(1, int(sy * k)))
    iw, ih = img.size
    a = np.empty(iw * ih * 4, dtype=np.float32)
    img.pixels.foreach_get(a)
    a = a.reshape(ih, iw, 4)
    canvas = np.ones((h, w, 4), dtype=np.float32)
    y0, x0 = (h - ih) // 2, (w - iw) // 2
    canvas[y0:y0 + ih, x0:x0 + iw] = a
    bpy.data.images.remove(img)
    return canvas


def compare_sheet(ref_dir: Path, files, out_path: Path, slug, cell_w=400):
    """Top row: turnaround reference PNGs, bottom row: Blender renders (same angles, same framing)."""
    import numpy as np
    cell_h = int(cell_w * 1.25)
    pad = 16
    views = [v for v in VIEWS if v in files]
    have_ref = any((ref_dir / f'{slug}_{v}.png').exists() for v in views)
    rows = 2 if have_ref else 1
    W = pad + len(views) * (cell_w + pad)
    Hh = pad + rows * (cell_h + pad)
    canvas = np.ones((Hh, W, 4), dtype=np.float32)
    canvas[..., :3] = 0.86
    for i, v in enumerate(views):
        x = pad + i * (cell_w + pad)
        cells = []
        if have_ref:
            rp = ref_dir / f'{slug}_{v}.png'
            cells.append(_load_rgba(rp, cell_w, cell_h) if rp.exists() else np.ones((cell_h, cell_w, 4), np.float32))
        cells.append(_load_rgba(files[v], cell_w, cell_h))
        for rI, c in enumerate(cells):
            yTop = pad + rI * (cell_h + pad)
            y = Hh - yTop - cell_h            # bpy pixel rows start at the bottom
            canvas[y:y + cell_h, x:x + cell_w] = c
    img = bpy.data.images.new('compare', W, Hh, alpha=False)
    img.pixels.foreach_set(canvas.ravel())
    img.filepath_raw = str(out_path)
    img.file_format = 'PNG'
    img.save()
    log('compare ->', out_path)


# ------------------------------------------------------------------ main
def main():
    a = parse()
    d = Path(a.dir).resolve()
    spec_p, model_p = d / 'spec.json', d / a.model
    for p in (spec_p, model_p):
        if not p.exists():
            raise SystemExit(f'Eksik dosya: {p}')
    spec = json.loads(spec_p.read_text(encoding='utf-8'))
    slug = spec.get('slug') or d.name
    out = d / 'blender'

    try:
        col, meshes, joints = build(d, spec, model_p)
    except SystemExit:
        raise
    except Exception:   # noqa: BLE001
        traceback.print_exc()
        log('HATA: model.py calistirilamadi (yukaridaki traceback).')
        sys.exit(3)

    lo, hi = bbox(meshes)
    tris = sum(len(p.vertices) - 2 for o in meshes for p in o.data.polygons)
    log(f'{len(meshes)} parca, ~{tris} ucgen (modifier oncesi), boy {hi.z - lo.z:.3f} m, '
        f'genislik {hi.x - lo.x:.3f} m, derinlik {hi.y - lo.y:.3f} m, taban z={lo.z:.3f}')

    arm = None
    if a.rig:
        arm = rigmod.build_rig(spec, joints, meshes)
        log('rig: armature', arm.name, 'kemik sayisi', len(arm.data.bones))

    refs = {}
    for v in VIEWS:
        rp = d / 'renders' / f'{slug}_{v}.png'
        if rp.exists():
            refs[v] = content_bbox(rp)
    cams, frames = add_cameras(meshes, {k: b for k, b in refs.items() if b})
    add_references(d, slug, frames)
    bpy.context.scene.camera = cams['front']

    setup_render(spec, a.engine, a.samples, a.size)
    if not a.no_export:
        fm = export_all(out, slug, arm is not None)
        log('export:', ', '.join(fm))
    out.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0   # no .blend1 backups
    bpy.ops.wm.save_as_mainfile(filepath=str(out / f'{slug}.blend'))
    log('blend ->', out / f'{slug}.blend')

    if not a.no_render:
        add_outlines(spec, a.outline, meshes)
        files = render_views(cams, out / 'renders', slug)
        compare_sheet(d / 'renders', files, out / 'renders' / f'{slug}_compare.png', slug)
    log('BITTI')


if __name__ == '__main__':
    main()
