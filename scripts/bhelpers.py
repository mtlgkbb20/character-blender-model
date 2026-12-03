"""Modeling helpers for model.py files (runs inside Blender, uses bpy + bmesh).

The API mirrors the `H` object of the character-turnaround plugin (three.js), so a
character.js can be translated almost line by line:

    three.js                       ->  Blender (this file)
    H.box(w,h,d,m,pos,rot,r)       ->  H.box(w,h,d,m,pos,rot,radius=r)
    root.add(...H.pair(x))         ->  H.pair(x)          (objects are added automatically)
    sword.position.set(x,y,z)      ->  H.place(sword, pos=(x,y,z), rot=(rx,ry,rz))

Coordinates are written in the SAME convention as the turnaround plugin:
1 unit = 1 m, feet on y = 0, Y is up, the character faces +Z, its LEFT side is +X.
Everything is parented to a root empty that rotates this "three.js space" into
Blender space (Z up, character facing -Y) and bake_all() bakes that into the meshes.
Rotations are Euler XYZ in three.js order (Blender rotation_mode 'ZYX').
"""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

TAU = math.pi * 2
_Y_UP = Matrix.Rotation(-math.pi / 2, 4, 'X')   # bmesh primitives are Z-up; turn them Y-up


def hex_to_linear(h):
    h = h.lstrip('#')
    if len(h) == 3:
        h = ''.join(c * 2 for c in h)
    out = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255.0
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return tuple(out)


def swap_side(name):
    """'arm.L' <-> 'arm.R', 'hand_L' <-> 'hand_R'."""
    if not name:
        return name
    for a, b in (('.L', '.R'), ('_L', '_R'), ('.l', '.r'), ('_l', '_r')):
        if name.endswith(a):
            return name[:-len(a)] + b
        if name.endswith(b):
            return name[:-len(b)] + a
    return name + '.R'


def _catmull_rom(pts, samples):
    """Centripetal Catmull-Rom through pts (like THREE.CatmullRomCurve3), arc-length resampled."""
    P = [Vector(p) for p in pts]
    if len(P) == 2:
        return [P[0].lerp(P[1], i / samples) for i in range(samples + 1)]
    ext = [P[0] + (P[0] - P[1])] + P + [P[-1] + (P[-1] - P[-2])]
    dense = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        t0 = 0.0
        t1 = t0 + max((p1 - p0).length ** 0.5, 1e-4)
        t2 = t1 + max((p2 - p1).length ** 0.5, 1e-4)
        t3 = t2 + max((p3 - p2).length ** 0.5, 1e-4)
        n = 24
        for k in range(n + (1 if i == len(ext) - 3 else 0)):
            t = t1 + (t2 - t1) * k / n
            a1 = (t1 - t) / (t1 - t0) * p0 + (t - t0) / (t1 - t0) * p1
            a2 = (t2 - t) / (t2 - t1) * p1 + (t - t1) / (t2 - t1) * p2
            a3 = (t3 - t) / (t3 - t2) * p2 + (t - t2) / (t3 - t2) * p3
            b1 = (t2 - t) / (t2 - t0) * a1 + (t - t0) / (t2 - t0) * a2
            b2 = (t3 - t) / (t3 - t1) * a2 + (t - t1) / (t3 - t1) * a3
            dense.append((t2 - t) / (t2 - t1) * b1 + (t - t1) / (t2 - t1) * b2)
    acc = [0.0]
    for i in range(1, len(dense)):
        acc.append(acc[-1] + (dense[i] - dense[i - 1]).length)
    total = acc[-1] or 1.0
    out, j = [], 0
    for s in range(samples + 1):
        d = total * s / samples
        while j < len(acc) - 2 and acc[j + 1] < d:
            j += 1
        seg = (acc[j + 1] - acc[j]) or 1.0
        out.append(dense[j].lerp(dense[j + 1], min(max((d - acc[j]) / seg, 0.0), 1.0)))
    return out


class Helpers:
    def __init__(self, spec, collection):
        self.spec = spec
        self.col = collection
        self.style = (spec.get('render') or {}).get('style', 'toon')
        self._mats = {}
        self.root = bpy.data.objects.new('ROOT_three_space', None)
        self.root.rotation_euler = (math.pi / 2, 0, 0)   # (x, y, z)three -> (x, -z, y)blender
        collection.objects.link(self.root)
        self.math = math
        self.Vector = Vector
        self.bpy = bpy
        self.bmesh = bmesh

    # ------------------------------------------------------------ materials
    def mat(self, color, emissive=None, emissive_strength=1.0, roughness=None, metalness=0.0,
            opacity=1.0, name=None, no_outline=False, **_ignored):
        """Principled BSDF material (exports cleanly to glTF/FBX). Same args as the three.js H.mat."""
        if roughness is None:
            roughness = 0.45 if self.style == 'toon' else 0.6
        key = (color, emissive, emissive_strength, roughness, metalness, opacity, name, no_outline)
        if key in self._mats:
            return self._mats[key]
        m = bpy.data.materials.new(name or ('M_' + color.lstrip('#')))
        m.use_nodes = True
        bsdf = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
        rgb = hex_to_linear(color)
        bsdf.inputs['Base Color'].default_value = (*rgb, 1.0)
        bsdf.inputs['Roughness'].default_value = roughness
        bsdf.inputs['Metallic'].default_value = metalness
        if emissive:
            bsdf.inputs['Emission Color'].default_value = (*hex_to_linear(emissive), 1.0)
            bsdf.inputs['Emission Strength'].default_value = emissive_strength
        if opacity < 1.0:
            bsdf.inputs['Alpha'].default_value = opacity
            if hasattr(m, 'surface_render_method'):
                m.surface_render_method = 'BLENDED'
        m.diffuse_color = (*rgb, opacity)
        m.roughness = roughness
        m['no_outline'] = bool(no_outline)
        self._mats[key] = m
        return m

    # ------------------------------------------------------------ core
    def _finish(self, bm, m, pos=None, rot=None, scale=None, name='part', smooth=True,
                bone=None, recalc=True):
        if recalc:
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        if smooth:
            if hasattr(me, 'shade_smooth'):
                me.shade_smooth()
            else:   # Blender < 4.1
                me.polygons.foreach_set('use_smooth', [True] * len(me.polygons))
        if m is not None:
            me.materials.append(m)
        ob = bpy.data.objects.new(name, me)
        self.col.objects.link(ob)
        ob.parent = self.root
        ob.rotation_mode = 'ZYX'          # == three.js Euler order 'XYZ'
        self.place(ob, pos, rot, scale)
        if bone:
            ob['bone'] = bone
        return ob

    def place(self, ob, pos=None, rot=None, scale=None):
        """Set position / rotation (three.js XYZ Euler, radians) / scale of an object or group."""
        if pos is not None:
            ob.location = tuple(pos)
        if rot is not None:
            ob.rotation_mode = 'ZYX'
            ob.rotation_euler = tuple(rot)
        if scale is not None:
            ob.scale = (scale,) * 3 if isinstance(scale, (int, float)) else tuple(scale)
        return ob

    def mesh_from(self, verts, faces, m, pos=None, rot=None, scale=None, name='custom', smooth=False, bone=None):
        """Custom mesh from vertex list [(x,y,z)] and face index lists."""
        bm = bmesh.new()
        vs = [bm.verts.new(v) for v in verts]
        for f in faces:
            bm.faces.new([vs[i] for i in f])
        return self._finish(bm, m, pos, rot, scale, name, smooth, bone)

    def _revolve(self, prof, seg, phi0=0.0, phil=TAU, cap_bottom=False, cap_top=False):
        """Revolve [(x,y)] around Y. Ring order gives outward normals for bottom-to-top profiles."""
        bm = bmesh.new()
        full = abs(phil - TAU) < 1e-6
        nj = seg if full else seg + 1
        rings = []
        for (x, y) in prof:
            if abs(x) < 1e-7:
                rings.append([bm.verts.new((0.0, y, 0.0))])
                continue
            ring = []
            for j in range(nj):
                a = phi0 + phil * j / seg
                ring.append(bm.verts.new((x * math.sin(a), y, x * math.cos(a))))
            rings.append(ring)
        for i in range(len(rings) - 1):
            A, B = rings[i], rings[i + 1]
            for j in range(seg):
                j2 = (j + 1) % nj if full else j + 1
                if len(A) == 1 and len(B) == 1:
                    continue
                if len(A) == 1:
                    bm.faces.new((A[0], B[j2], B[j]))
                elif len(B) == 1:
                    bm.faces.new((A[j], A[j2], B[0]))
                else:
                    bm.faces.new((A[j], A[j2], B[j2], B[j]))
        for ring, top in ((rings[0], False), (rings[-1], True)):
            if len(ring) < 3 or not (cap_top if top else cap_bottom):
                continue
            vs = list(ring)
            if not full:
                vs = vs + [bm.verts.new((0.0, ring[0].co.y, 0.0))]
            bm.faces.new(vs if top else list(reversed(vs)))
        return bm

    # ------------------------------------------------------------ primitives
    def box(self, w, h, d, m, pos=None, rot=None, radius=0.0, name='box', bone=None):
        """Box w x h x d (x, y, z). radius > 0 adds a Bevel modifier (rounded corners)."""
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, vec=(w, h, d), verts=bm.verts)
        ob = self._finish(bm, m, pos, rot, None, name, smooth=radius > 0, bone=bone)
        if radius > 0:
            bev = ob.modifiers.new('Bevel', 'BEVEL')
            bev.width = min(radius, w / 2, h / 2, d / 2) * 0.999
            bev.segments = 3
            bev.limit_method = 'NONE'
            bev.harden_normals = False
        return ob

    def sphere(self, r, m, pos=None, scale=None, seg=32, name='sphere', bone=None):
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, round(seg * 0.75)), radius=r)
        bmesh.ops.transform(bm, matrix=_Y_UP, verts=bm.verts)
        return self._finish(bm, m, pos, None, scale, name, True, bone)

    def ico(self, r, m, pos=None, rot=None, scale=None, subdiv=0, name='gem', bone=None):
        """Icosphere; subdiv=0 gives a faceted gem."""
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=max(1, subdiv + 1), radius=r)
        return self._finish(bm, m, pos, rot, scale, name, smooth=subdiv > 1, bone=bone)

    def octahedron(self, r, m, pos=None, rot=None, scale=None, name='crystal', bone=None):
        v = [(r, 0, 0), (-r, 0, 0), (0, r, 0), (0, -r, 0), (0, 0, r), (0, 0, -r)]
        f = [(0, 2, 4), (4, 2, 1), (1, 2, 5), (5, 2, 0), (4, 3, 0), (1, 3, 4), (5, 3, 1), (0, 3, 5)]
        bm = bmesh.new()
        vs = [bm.verts.new(p) for p in v]
        for t in f:
            bm.faces.new([vs[i] for i in t])
        return self._finish(bm, m, pos, rot, scale, name, smooth=False, bone=bone)

    def capsule(self, r, length, m, pos=None, rot=None, name='capsule', bone=None, seg=20):
        """Capsule on local Y, centered; length = straight middle part (total = length + 2r)."""
        h, n = length / 2, 8
        prof = [(0.0, -h - r)]
        prof += [(r * math.sin(math.pi / 2 * k / n), -h - r * math.cos(math.pi / 2 * k / n)) for k in range(1, n + 1)]
        prof += [(r * math.cos(math.pi / 2 * k / n), h + r * math.sin(math.pi / 2 * k / n)) for k in range(0, n)]
        prof += [(0.0, h + r)]
        return self._finish(self._revolve(prof, seg), m, pos, rot, None, name, True, bone)

    def cyl(self, r_top, r_bot, h, m, pos=None, rot=None, seg=28, open=False,
            theta_start=0.0, theta_len=TAU, name='cylinder', bone=None, thickness=0.0):
        """Cylinder / truncated cone on local Y (like THREE.CylinderGeometry).
        open=True with theta_start/theta_len makes a curved sheet (capes, shields);
        thickness > 0 adds a Solidify modifier to that sheet."""
        bm = self._revolve([(r_bot, -h / 2), (r_top, h / 2)], seg, theta_start, theta_len,
                           cap_bottom=not open, cap_top=not open)
        ob = self._finish(bm, m, pos, rot, None, name, True, bone, recalc=not open)
        if thickness > 0:
            sol = ob.modifiers.new('Solidify', 'SOLIDIFY')
            sol.thickness = thickness
            sol.offset = 0
        return ob

    def cone(self, r, h, m, pos=None, rot=None, seg=24, name='cone', bone=None):
        return self.cyl(0.0, r, h, m, pos, rot, seg, name=name, bone=bone)

    def torus(self, r, tube, m, pos=None, rot=None, arc=TAU, name='torus', bone=None, radial=14, tubular=40):
        """Ring in the local XY plane around Z (same as THREE.TorusGeometry: rotate x by pi/2 to lay it flat)."""
        bm = bmesh.new()
        full = abs(arc - TAU) < 1e-6
        nu = tubular if full else tubular + 1
        grid = []
        for i in range(nu):
            u = arc * i / tubular
            row = []
            for j in range(radial):
                v = TAU * j / radial
                row.append(bm.verts.new(((r + tube * math.cos(v)) * math.cos(u),
                                         (r + tube * math.cos(v)) * math.sin(u), tube * math.sin(v))))
            grid.append(row)
        for i in range(tubular):
            i2 = (i + 1) % nu if full else i + 1
            for j in range(radial):
                j2 = (j + 1) % radial
                bm.faces.new((grid[i][j], grid[i2][j], grid[i2][j2], grid[i][j2]))
        if not full:
            bm.faces.new(list(reversed(grid[0])))
            bm.faces.new(grid[-1])
        return self._finish(bm, m, pos, rot, None, name, True, bone)

    def lathe(self, pts, m, pos=None, rot=None, seg=40, name='lathe', bone=None, caps=False):
        """Revolve a 2D profile [[x,y],...] around Y (torsos, skirts, helmets, boots)."""
        p = list(reversed(pts)) if pts[0][1] > pts[-1][1] else list(pts)
        bm = self._revolve(p, seg, cap_bottom=caps, cap_top=caps)
        return self._finish(bm, m, pos, rot, None, name, True, bone, recalc=False)

    def extrude(self, pts, depth, m, pos=None, rot=None, bevel=0.004, name='plate', bone=None):
        """Flat 2D outline [[x,y],...] extruded along Z, centered (blades, wings, emblems, ears)."""
        area = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
                   for i in range(len(pts)))
        p = pts if area > 0 else list(reversed(pts))
        bm = bmesh.new()
        front = [bm.verts.new((x, y, depth / 2)) for x, y in p]
        back = [bm.verts.new((x, y, -depth / 2)) for x, y in p]
        bm.faces.new(front)
        bm.faces.new(list(reversed(back)))
        n = len(p)
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((back[i], back[j], front[j], front[i]))
        ob = self._finish(bm, m, pos, rot, None, name, smooth=False, bone=bone)
        if bevel > 0:
            bev = ob.modifiers.new('Bevel', 'BEVEL')
            bev.width = bevel
            bev.segments = 2
            bev.limit_method = 'ANGLE'
        return ob

    def tube(self, points, radius, m, taper=False, seg=48, radial=12, name='tube', bone=None, caps=True):
        """Tube along a smooth curve through points (hair strands, tails, curled horns, straps).
        taper=True shrinks the radius toward the last point (like the three.js helper)."""
        C = _catmull_rom(points, seg)
        T = []
        for i in range(len(C)):
            a, b = C[max(i - 1, 0)], C[min(i + 1, len(C) - 1)]
            T.append((b - a).normalized())
        ref = Vector((0, 1, 0)) if abs(T[0].y) < 0.9 else Vector((1, 0, 0))
        N = T[0].cross(ref).normalized()
        bm = bmesh.new()
        rings = []
        for i, c in enumerate(C):
            if i > 0:   # parallel transport
                N = (N - T[i] * N.dot(T[i])).normalized()
            B = T[i].cross(N)
            rr = radius * ((1 - (i / seg) * 0.92) if taper else 1.0)
            rings.append([bm.verts.new(c + (N * math.cos(TAU * j / radial) + B * math.sin(TAU * j / radial)) * rr)
                          for j in range(radial)])
        for i in range(len(rings) - 1):
            for j in range(radial):
                j2 = (j + 1) % radial
                bm.faces.new((rings[i][j], rings[i][j2], rings[i + 1][j2], rings[i + 1][j]))
        if caps:
            bm.faces.new(rings[0])
            bm.faces.new(list(reversed(rings[-1])))
        return self._finish(bm, m, None, None, None, name, True, bone)

    def limb(self, a, b, r, m, r_end=None, name='limb', bone=None):
        """Capsule between points a and b (r_end given: tapered cylinder r at a -> r_end at b)."""
        a, b = Vector(a), Vector(b)
        d = b - a
        ln = max(d.length, 1e-4)
        if r_end is None:
            ob = self.capsule(r, ln, m, name=name, bone=bone)
        else:
            ob = self.cyl(r_end, r, ln, m, name=name, bone=bone, seg=24)
        ob.location = (a + b) / 2
        ob.rotation_mode = 'QUATERNION'
        ob.rotation_quaternion = Vector((0, 1, 0)).rotation_difference(d.normalized())
        return ob

    # ------------------------------------------------------------ Blender modifiers
    def subdiv(self, ob, levels=1):
        """Subdivision Surface modifier: smoother organic shapes (kept editable in the .blend)."""
        mod = ob.modifiers.new('Subdivision', 'SUBSURF')
        mod.levels = mod.render_levels = levels
        return ob

    def solidify(self, ob, thickness=0.01):
        """Give a flat sheet (cape, wing membrane, cloth) real thickness."""
        mod = ob.modifiers.new('Solidify', 'SOLIDIFY')
        mod.thickness = thickness
        mod.offset = 0
        return ob

    def bevel(self, ob, width=0.005, segments=2):
        mod = ob.modifiers.new('Bevel', 'BEVEL')
        mod.width, mod.segments, mod.limit_method = width, segments, 'ANGLE'
        return ob

    # ------------------------------------------------------------ hierarchy
    def group(self, *children, name='group', bone=None, pos=None, rot=None, scale=None):
        g = bpy.data.objects.new(name, None)
        g.empty_display_size = 0.05
        self.col.objects.link(g)
        g.parent = self.root
        g.rotation_mode = 'ZYX'
        for c in children:
            for o in (c if isinstance(c, (list, tuple)) else [c]):
                if o is not None:
                    o.parent = g
        if bone:
            g['bone'] = bone
        return self.place(g, pos, rot, scale)

    def _copy_tree(self, ob, parent):
        c = ob.copy()
        if ob.data is not None:
            c.data = ob.data.copy()
        c.name = swap_side(ob.name.split('.0')[0] if '.0' in ob.name else ob.name)
        if 'bone' in ob:
            c['bone'] = swap_side(ob['bone'])
        self.col.objects.link(c)
        c.parent = parent
        for ch in ob.children:
            self._copy_tree(ch, c)
        return c

    def mirror_x(self, ob):
        """Mirrored copy across X = 0 (build the left side, get the right side). Names/bones .L -> .R."""
        w = bpy.data.objects.new('mirror', None)
        self.col.objects.link(w)
        w.parent = self.root
        w.scale = (-1, 1, 1)
        self._copy_tree(ob, w)
        return w

    def pair(self, ob):
        return [ob, self.mirror_x(ob)]

    def v(self, x=0.0, y=0.0, z=0.0):
        return Vector((x, y, z))


def bake_all(collection):
    """Bake every transform (root conversion, groups, mirrors) into mesh data, drop the empties.
    Returns the list of mesh objects, now unparented with identity transforms in Blender space."""
    bpy.context.view_layer.update()
    meshes = [o for o in collection.objects if o.type == 'MESH']
    for o in meshes:
        bone, p = o.get('bone'), o.parent
        while bone is None and p is not None:
            bone, p = p.get('bone'), p.parent
        mw = o.matrix_world.copy()
        o.parent = None
        o.data.transform(mw)
        o.matrix_world = Matrix.Identity(4)
        if bone:
            o['bone'] = bone
        bm = bmesh.new()
        bm.from_mesh(o.data)
        if mw.determinant() < 0:      # mirrored copy: fix the winding
            bmesh.ops.reverse_faces(bm, faces=bm.faces)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
        bm.to_mesh(o.data)
        bm.free()
        o.data.update()
    for o in list(collection.objects):
        if o.type == 'EMPTY':
            bpy.data.objects.remove(o, do_unlink=True)
    for o in meshes:   # tidy names: "box.003" -> keep, but mesh data follows object name
        o.data.name = o.name
    bpy.context.view_layer.update()   # refresh bound boxes after the bake
    return meshes
