"""Simple humanoid armature + rigid skinning for primitive-built characters.

Joints are given in turnaround (three.js) space: Y up, character faces +Z, its left is +X.
model.py may define `rig_joints(spec)` returning any of the keys below (left side only,
'.L'); missing keys are estimated from spec.height_m / spec.head_heights in an A-pose.
Each part is skinned 100% to one bone: the part's `bone=` tag if given, otherwise the
bone closest to the part's center. Good enough to pose and animate a blockout.
"""
import math

import bpy
from mathutils import Vector

BONES = [  # name, head joint, tail joint, parent
    ('hips', 'hips', 'spine', None),
    ('chest', 'spine', 'neck', 'hips'),
    ('neck', 'neck', 'head', 'chest'),
    ('head', 'head', 'head_top', 'neck'),
    ('shoulder.L', 'clavicle.L', 'shoulder.L', 'chest'),
    ('upper_arm.L', 'shoulder.L', 'elbow.L', 'shoulder.L'),
    ('forearm.L', 'elbow.L', 'wrist.L', 'upper_arm.L'),
    ('hand.L', 'wrist.L', 'hand_end.L', 'forearm.L'),
    ('thigh.L', 'hip.L', 'knee.L', 'hips'),
    ('shin.L', 'knee.L', 'ankle.L', 'thigh.L'),
    ('foot.L', 'ankle.L', 'toe.L', 'shin.L'),
]
ALIASES = {'torso': 'chest', 'spine': 'chest', 'pelvis': 'hips', 'root': 'hips',
           'arm': 'upper_arm', 'leg': 'thigh', 'calf': 'shin', 'lower_arm': 'forearm'}


def default_joints(spec):
    h = float(spec.get('height_m', 1.75))
    hh = h / float(spec.get('head_heights', 7))
    body = spec.get('body') or {}
    sw = float(body.get('shoulder_width_m', max(0.22 * h, 1.9 * hh)))
    sh_y = h - 1.5 * hh
    hips_y = h * 0.5
    a = math.radians(25)
    up_l, fo_l, ha_l = 1.45 * hh, 1.25 * hh, 0.75 * hh
    sh = Vector((sw / 2, sh_y, 0))
    dirv = Vector((math.sin(a), -math.cos(a), 0.03))
    el = sh + dirv * up_l
    wr = el + dirv * fo_l
    return {
        'hips': (0, hips_y, 0), 'spine': (0, hips_y + (sh_y - hips_y) * 0.5, 0),
        'neck': (0, h - 1.15 * hh, 0), 'head': (0, h - 0.95 * hh, 0), 'head_top': (0, h, 0),
        'clavicle.L': (0.03 * h, sh_y + 0.1 * hh, 0), 'shoulder.L': tuple(sh),
        'elbow.L': tuple(el), 'wrist.L': tuple(wr), 'hand_end.L': tuple(wr + dirv * ha_l),
        'hip.L': (0.055 * h, hips_y - 0.15 * hh, 0), 'knee.L': (0.06 * h, h * 0.27, 0.01),
        'ankle.L': (0.06 * h, 0.045 * h, 0), 'toe.L': (0.06 * h, 0.01, 0.1 * h),
    }


def _b(p):  # three.js space -> Blender space
    return Vector((p[0], -p[2], p[1]))


def _mirror(name):
    return name[:-2] + '.R' if name.endswith('.L') else name


def resolve_bone(tag, names):
    if not tag:
        return None
    if tag in names:
        return tag
    base, side = (tag[:-2], tag[-2:]) if tag[-2:] in ('.L', '.R', '_L', '_R') else (tag, '')
    side = side.replace('_', '.')
    base = ALIASES.get(base, base)
    cand = base + side
    return cand if cand in names else (base if base in names else None)


def build_rig(spec, joints, meshes):
    J = default_joints(spec)
    for k, v in (joints or {}).items():
        J[k] = tuple(v)
    for k in list(J):
        if k.endswith('.L'):
            x, y, z = J[k]
            J[k[:-2] + '.R'] = (-x, y, z)

    ad = bpy.data.armatures.new('Rig')
    arm = bpy.data.objects.new('Rig', ad)
    bpy.context.scene.collection.objects.link(arm)
    ad.display_type = 'STICK'
    arm.show_in_front = True
    vl = bpy.context.view_layer
    for o in bpy.data.objects:
        if o and o.name in vl.objects:
            o.select_set(False)
    vl.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    eb = ad.edit_bones
    defs = []
    for name, a, b, parent in BONES:
        defs.append((name, a, b, parent))
        if name.endswith('.L'):
            defs.append((_mirror(name), _mirror(a), _mirror(b), _mirror(parent) if parent else None))
    for name, a, b, parent in defs:
        bone = eb.new(name)
        bone.head, bone.tail = _b(J[a]), _b(J[b])
        if (bone.tail - bone.head).length < 1e-3:
            bone.tail = bone.head + Vector((0, 0, 0.05))
        bone.roll = 0
    for name, a, b, parent in defs:
        if parent:
            eb[name].parent = eb[parent]
            eb[name].use_connect = (eb[parent].tail - eb[name].head).length < 1e-4
    segs = {b.name: (b.head.copy(), b.tail.copy()) for b in eb}
    bpy.ops.object.mode_set(mode='OBJECT')

    names = set(segs)
    for o in meshes:
        bone = resolve_bone(o.get('bone'), names)
        if bone is None:
            c = sum((o.matrix_world @ Vector(v) for v in o.bound_box), Vector()) / 8
            best = None
            for n, (h, t) in segs.items():
                ab = t - h
                k = max(0.0, min(1.0, (c - h).dot(ab) / max(ab.length_squared, 1e-9)))
                dist = (c - (h + ab * k)).length
                if best is None or dist < best[0]:
                    best = (dist, n)
            bone = best[1]
        vg = o.vertex_groups.new(name=bone)
        vg.add(list(range(len(o.data.vertices))), 1.0, 'REPLACE')
        mod = o.modifiers.new('Armature', 'ARMATURE')
        mod.object = arm
        o.parent = arm
        o['skinned_to'] = bone
    return arm
