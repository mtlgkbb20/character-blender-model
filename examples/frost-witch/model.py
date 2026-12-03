# Frost Witch: chibi example (3 heads tall). Same coordinates as the turnaround plugin:
# feet on y = 0, Y up, facing +Z, character's LEFT = +X (staff in the right hand = -X).
import math


def build_character(H, spec):
    P = spec['palette']
    m = {
        'skin': H.mat(P['skin'], name='Skin'), 'hair': H.mat(P['hair'], name='Hair'),
        'robe': H.mat(P['robe'], name='Robe'), 'trim': H.mat(P['robe_trim'], name='Trim'),
        'hat': H.mat(P['hat'], name='Hat'),
        'crystal': H.mat(P['crystal'], emissive=P['crystal'], emissive_strength=1.5, roughness=0.1, name='Crystal'),
        'wood': H.mat(P['wood'], roughness=0.8, name='Wood'), 'boot': H.mat(P['boot'], name='Boot'),
        'eye': H.mat('#2a3550', no_outline=True, name='Eye'),
    }
    HH = spec['height_m'] / spec['head_heights']
    headY, neckY = spec['height_m'] - HH * 0.55, spec['height_m'] - HH * 1.05

    # robe (bell) closed at the bottom so the mesh is watertight, plus trim ring
    H.lathe([[0.0, 0.12], [0.26, 0.12], [0.22, 0.3], [0.15, 0.55], [0.1, neckY - 0.02], [0.05, neckY + 0.02], [0.0, neckY + 0.02]],
            m['robe'], name='robe', bone='chest')
    H.torus(0.255, 0.02, m['trim'], [0, 0.13, 0], [math.pi / 2, 0, 0], name='robe_trim', bone='hips')
    H.pair(H.box(0.09, 0.1, 0.16, m['boot'], [0.08, 0.05, 0.03], radius=0.03, name='boot.L', bone='foot.L'))
    H.pair(H.limb([0.08, 0.1, 0.0], [0.08, 0.3, 0.0], 0.035, m['boot'], name='leg.L', bone='shin.L'))

    # arms with flared sleeves (A-pose)
    arm = H.group(
        H.limb([0.1, neckY - 0.04, 0], [0.22, neckY - 0.3, 0.02], 0.045, m['robe'], 0.07, name='sleeve.L', bone='upper_arm.L'),
        H.sphere(0.04, m['skin'], [0.235, neckY - 0.34, 0.03], name='hand.L', bone='hand.L'),
        name='arm.L')
    H.pair(arm)

    # head, eyes, hair
    H.sphere(HH * 0.5, m['skin'], [0, headY, 0], [1, 0.95, 0.95], name='head', bone='head')
    H.pair(H.sphere(0.025, m['eye'], [0.06, headY - 0.01, 0.17], [0.8, 1.2, 0.5], name='eye.L', bone='head'))
    H.subdiv(H.sphere(HH * 0.53, m['hair'], [0, headY + 0.03, -0.03], [1, 0.95, 0.95], seg=24, name='hair', bone='head'))
    for i, x in enumerate([-0.1, -0.05, 0, 0.05, 0.1]):
        H.tube([[x, headY + 0.12, 0.1], [x * 1.1, headY + 0.05, 0.17], [x * 1.15, headY - 0.02, 0.17]],
               0.03, m['hair'], taper=True, name=f'bang_{i}', bone='head')
    for i, x in enumerate([-0.12, -0.06, 0, 0.06, 0.12]):
        H.tube([[x, headY, -0.12], [x * 1.3, headY - 0.25, -0.17], [x * 1.5, headY - 0.5, -0.14]],
               0.045, m['hair'], taper=True, name=f'long_hair_{i}', bone='head')

    # hat: brim + trim band + bent cone
    H.cyl(0.3, 0.3, 0.015, m['hat'], [0, headY + 0.13, 0], seg=48, name='hat_brim', bone='head')
    H.torus(0.17, 0.018, m['trim'], [0, headY + 0.15, 0], [math.pi / 2, 0, 0], name='hat_band', bone='head')
    H.tube([[0, headY + 0.14, 0], [0, headY + 0.35, -0.03], [0.02, headY + 0.48, -0.12], [0.08, headY + 0.52, -0.2]],
           0.17, m['hat'], taper=True, radial=24, name='hat_cone', bone='head')

    # staff in the right hand (-X)
    staff = H.group(
        H.cyl(0.015, 0.018, 1.1, m['wood'], [0, 0.15, 0], name='staff_pole'),
        H.torus(0.06, 0.012, m['wood'], [0, 0.74, 0], name='staff_ring'),
        H.octahedron(0.06, m['crystal'], [0, 0.76, 0], scale=[0.8, 1.5, 0.8], name='staff_crystal'),
        name='staff', bone='hand.R')
    H.place(staff, pos=(-0.235, neckY - 0.34, 0.03), rot=(0, 0, 0.08))
