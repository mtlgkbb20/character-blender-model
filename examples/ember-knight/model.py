# Ember Knight: Blender version of the character-turnaround example (character.js).
# Contract: define build_character(H, spec). Coordinates in turnaround space:
# feet on y = 0, Y up, facing +Z, character's LEFT is +X (right hand = -X).
import math


def build_character(H, spec):
    P = spec['palette']
    m = {
        'armor': H.mat(P['armor'], metalness=0.6, roughness=0.35, name='Armor'),
        'armor_dark': H.mat(P['armor_dark'], metalness=0.5, roughness=0.4, name='ArmorDark'),
        'cape': H.mat(P['cape'], name='Cape'),
        'skin': H.mat(P['skin'], name='Skin'),
        'hair': H.mat(P['hair'], name='Hair'),
        'gold': H.mat(P['gold'], metalness=0.8, roughness=0.3, name='Gold'),
        'leather': H.mat(P['leather'], roughness=0.7, name='Leather'),
        'ember': H.mat(P['ember'], emissive=P['ember'], emissive_strength=2.0, no_outline=True, name='Ember'),
        'eye': H.mat('#1b1b22', no_outline=True, name='Eye'),
    }
    HH = spec['height_m'] / spec['head_heights']
    hipY, chestY, neckY, headY = HH * 3.4, HH * 4.9, HH * 5.45, HH * 5.95

    # ---- legs (left side, mirrored to the right)
    leg = H.group(
        H.limb([0.11, hipY, 0], [0.12, HH * 1.75, 0.01], 0.075, m['armor_dark'], name='thigh.L'),
        H.sphere(0.085, m['armor'], [0.12, HH * 1.75, 0.03], name='knee_cap.L'),
        H.limb([0.12, HH * 1.75, 0], [0.12, 0.12, 0], 0.065, m['armor'], name='shin.L', bone='shin.L'),
        H.box(0.13, 0.1, 0.26, m['leather'], [0.12, 0.05, 0.04], radius=0.03, name='boot.L', bone='foot.L'),
        name='leg.L')
    H.pair(leg)

    # ---- torso
    H.cyl(0.17, 0.15, 0.16, m['leather'], [0, hipY, 0], name='belt', bone='hips')
    H.box(0.07, 0.06, 0.03, m['gold'], [0, hipY, 0.16], radius=0.01, name='buckle', bone='hips')
    H.lathe([[0.15, 0], [0.2, 0.18], [0.24, 0.42], [0.2, 0.58], [0.08, 0.62]], m['armor'],
            [0, hipY + 0.06, 0], name='cuirass', bone='chest')
    H.extrude([[0, 0.07], [0.05, 0], [0, -0.08], [-0.05, 0]], 0.02, m['ember'], [0, chestY, 0.215],
              name='chest_gem', bone='chest')
    H.lathe([[0.17, 0.02], [0.22, -0.18], [0.0, -0.18]], m['armor_dark'], [0, hipY - 0.05, 0],
            name='tasset', bone='hips')

    # ---- arms
    shY = chestY + 0.05
    arm = H.group(
        H.sphere(0.1, m['armor'], [0.25, shY, 0], [1, 0.8, 1], name='pauldron.L', bone='shoulder.L'),
        H.limb([0.25, shY, 0], [0.31, shY - 0.3, 0.02], 0.055, m['armor_dark'], name='upper_arm.L', bone='upper_arm.L'),
        H.limb([0.31, shY - 0.3, 0.02], [0.33, shY - 0.56, 0.06], 0.05, m['armor'], name='forearm.L', bone='forearm.L'),
        H.sphere(0.05, m['leather'], [0.335, shY - 0.6, 0.07], name='glove.L', bone='hand.L'),
        name='arm.L')
    H.pair(arm)
    H.torus(0.09, 0.02, m['gold'], [0.25, shY + 0.02, 0], [math.pi / 2, 0, 0], name='pauldron_ring.L', bone='shoulder.L')

    # ---- head
    H.cyl(0.05, 0.055, 0.1, m['skin'], [0, neckY, 0], name='neck', bone='neck')
    H.sphere(HH * 0.46, m['skin'], [0, headY, 0.01], [0.9, 1, 0.95], name='head', bone='head')
    H.pair(H.sphere(0.014, m['eye'], [0.04, headY + 0.01, 0.115], name='eye.L', bone='head'))
    H.sphere(HH * 0.48, m['hair'], [0, headY + 0.04, -0.02], [0.95, 0.9, 0.95], name='hair', bone='head')
    for i, x in enumerate([-0.06, -0.02, 0.03, 0.07]):
        H.tube([[x, headY + 0.11, 0.07], [x * 1.2, headY + 0.07, 0.115], [x * 1.3, headY + 0.02, 0.118]],
               0.018, m['hair'], taper=True, name=f'fringe_{i}', bone='head')
    H.torus(0.115, 0.012, m['gold'], [0, headY + 0.07, 0.0], [math.pi / 2 - 0.15, 0, 0], name='circlet', bone='head')
    H.pair(H.tube([[0.08, headY + 0.1, 0.03], [0.14, headY + 0.17, 0.0], [0.15, headY + 0.27, -0.06]],
                  0.022, m['gold'], taper=True, name='horn.L', bone='head'))

    # ---- cape: open curved sheet behind the back, given a little thickness
    H.cyl(0.27, 0.42, 1.05, m['cape'], [0, chestY - 0.42, -0.03], seg=32, open=True,
          theta_start=math.pi * 0.62, theta_len=math.pi * 0.76, thickness=0.012, name='cape', bone='chest')

    # ---- sword in the right hand (character's right = -X)
    sword = H.group(
        H.extrude([[-0.03, 0], [0.03, 0], [0.025, 0.72], [0, 0.8], [-0.025, 0.72]], 0.012, m['armor'], [0, 0.06, 0], name='blade'),
        H.box(0.2, 0.03, 0.04, m['gold'], [0, 0.05, 0], radius=0.01, name='crossguard'),
        H.cyl(0.018, 0.018, 0.14, m['leather'], [0, -0.03, 0], name='grip'),
        H.sphere(0.03, m['ember'], [0, -0.11, 0], name='pommel'),
        H.extrude([[-0.012, 0.1], [0.012, 0.1], [0.008, 0.6], [0, 0.65], [-0.008, 0.6]], 0.014, m['ember'], [0, 0.06, 0], name='blade_flame'),
        name='sword', bone='hand.R')
    H.place(sword, pos=(-0.335, shY - 0.6, 0.07), rot=(0.25, 0, 0.1))


def rig_joints(spec):
    """Optional: exact joint positions for --rig (left side; right side is mirrored)."""
    HH = spec['height_m'] / spec['head_heights']
    hipY, chestY, neckY, headY = HH * 3.4, HH * 4.9, HH * 5.45, HH * 5.95
    shY = chestY + 0.05
    return {
        'hips': (0, hipY, 0), 'spine': (0, (hipY + shY) / 2, 0), 'neck': (0, neckY - 0.05, 0),
        'head': (0, neckY + 0.05, 0), 'head_top': (0, spec['height_m'], 0),
        'clavicle.L': (0.06, shY, 0), 'shoulder.L': (0.25, shY, 0), 'elbow.L': (0.31, shY - 0.3, 0.02),
        'wrist.L': (0.33, shY - 0.56, 0.06), 'hand_end.L': (0.34, shY - 0.66, 0.07),
        'hip.L': (0.11, hipY, 0), 'knee.L': (0.12, HH * 1.75, 0.01), 'ankle.L': (0.12, 0.12, 0),
        'toe.L': (0.12, 0.03, 0.16),
    }
