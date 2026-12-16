"""Animation d'intro MILES v2 — studio, boîte aplatie, aura multicolore, transition douce.

Lancement :
  blender -b --factory-startup -P tools/intro_animation/build_intro.py -- --mode preview --out <dossier>
  blender -b --factory-startup -P tools/intro_animation/build_intro.py -- --mode render --out <dossier_frames>

Durée 10 s, 1920x1080, 60 i/s (600 images).
Déroulé :
  0.0 - 1.6  : studio sombre (cyclorama, plantes, mur de lattes, faisceau lumineux), boîte
               monochrome sur son socle, rotation lente, caméra large qui se rapproche.
  1.6 - 5.1  : médaillon MILES lumineux qui descend, tourne et s'aligne au-dessus du centre.
  5.16       : emboîtement ; aura multicolore + onde lumineuse révèlent le bleu de la boîte.
  5.16 - 6.67: maintien, lueur multicolore qui s'apaise, faisceau continu sur la boîte.
  6.67 - 7.6 : détachement progressif du médaillon (dans le cadre), fondu/morphose douce
               vers la tuile MILES (même position, même taille).
  7.6 - 9.25 : vol fluide en courbe vers l'emplacement exact du logo dans l'interface ;
               le studio s'efface vers le fond uni #050912.
  9.25 - 10.0: logo exact à (221.78, 123.04) px, taille 76.56 px (logo 56 px CSS en 1180x790).
"""

from __future__ import annotations

import argparse
import math
import random
import sys
from pathlib import Path

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
LOGO_TILE = REPO / "tools" / "assets" / "miles-logo-256.png"
BADGE_TEX = HERE / "badge.png"
BOX_STL = HERE / "models" / "box.stl"
LID_STL = HERE / "models" / "lid.stl"

FPS = 60
DURATION = 10.0
FRAME_START = 1
FRAME_END = int(DURATION * FPS)  # 600

UI_BG_HEX = "#050912"
UI_TARGET_X = 221.78
UI_TARGET_Y = 123.04
UI_TARGET_SIZE = 76.56

LID_TOP = 0.0640  # dessus du couvercle aplati (mètres)
SEAT_Z = LID_TOP + 0.0004  # médaillon posé sur la surface aplatie

IMPACT_T = 5.16
DETACH_T = 6.67
CROSS_T = 7.40


def lin_from_srgb(r: int, g: int, b: int):
    def f(c: float) -> float:
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return (f(r), f(g), f(b), 1.0)


def hex_lin(value: str):
    value = value.lstrip("#")
    return lin_from_srgb(int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


def frame_at(t: float) -> int:
    return max(FRAME_START, min(FRAME_END, int(round(t * FPS)) + 1))


def smoothstep(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)


def set_socket(node, name: str, value) -> None:
    if name in node.inputs:
        node.inputs[name].default_value = value


def new_material(name: str):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (900, 0)
    return mat, nt, out


def apply_stl_import(path: Path, name: str):
    before = set(bpy.data.objects)
    try:
        bpy.ops.wm.stl_import(filepath=str(path))
    except Exception:
        bpy.ops.import_mesh.stl(filepath=str(path))
    created = [o for o in bpy.data.objects if o not in before]
    obj = created[0]
    obj.name = name
    obj.scale = (0.001, 0.001, 0.001)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.select_set(False)
    return obj


# ---------------------------------------------------------------------------
# Matériaux
# ---------------------------------------------------------------------------


def make_sweep_material(name: str, gray_hex: str, blue_hex: str):
    """Plastique imprimé en 3D réaliste : primaire gris mat -> bleu cobalt, micro-stries, vernis."""
    mat, nt, out = new_material(name)
    nodes, links = nt.nodes, nt.links
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (620, 0)
    set_socket(bsdf, "Roughness", 0.36)
    set_socket(bsdf, "Metallic", 0.02)
    if "Coat Weight" in bsdf.inputs:
        set_socket(bsdf, "Coat Weight", 0.22)
        set_socket(bsdf, "Coat Roughness", 0.12)
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tex = nodes.new("ShaderNodeTexCoord")
    tex.location = (-1500, 120)
    sep = nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-1300, 120)
    links.new(tex.outputs["Object"], sep.inputs["Vector"])

    # --- Lignes de dépôt 3D imprimé (très fines) + micro-grain plastique ---
    wave = nodes.new("ShaderNodeTexWave")
    wave.wave_type = "BANDS"
    wave.bands_direction = "Z"
    wave.wave_profile = "SIN"
    wave.inputs["Scale"].default_value = 190.0
    wave.inputs["Distortion"].default_value = 0.15
    wave.inputs["Detail"].default_value = 1.0
    wave.location = (-1080, -420)
    links.new(tex.outputs["Object"], wave.inputs["Vector"])
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 65.0
    noise.inputs["Detail"].default_value = 3.0
    noise.inputs["Roughness"].default_value = 0.55
    noise.location = (-1080, -680)
    links.new(tex.outputs["Object"], noise.inputs["Vector"])
    add_bump = nodes.new("ShaderNodeMath")
    add_bump.operation = "ADD"
    add_bump.location = (-840, -520)
    links.new(wave.outputs["Fac"], add_bump.inputs[0])
    mul_n = nodes.new("ShaderNodeMath")
    mul_n.operation = "MULTIPLY"
    mul_n.location = (-980, -660)
    links.new(noise.outputs["Fac"], mul_n.inputs[0])
    mul_n.inputs[1].default_value = 0.22
    links.new(mul_n.outputs[0], add_bump.inputs[1])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.11
    bump.inputs["Distance"].default_value = 0.00022
    bump.location = (-620, -480)
    links.new(add_bump.outputs[0], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    # --- Distance radiale XY autour du centre du logo ---
    mulx = nodes.new("ShaderNodeMath")
    mulx.operation = "MULTIPLY"
    mulx.location = (-1040, 220)
    links.new(sep.outputs["X"], mulx.inputs[0])
    links.new(sep.outputs["X"], mulx.inputs[1])
    muly = nodes.new("ShaderNodeMath")
    muly.operation = "MULTIPLY"
    muly.location = (-1040, 60)
    links.new(sep.outputs["Y"], muly.inputs[0])
    links.new(sep.outputs["Y"], muly.inputs[1])
    add = nodes.new("ShaderNodeMath")
    add.operation = "ADD"
    add.location = (-860, 140)
    links.new(mulx.outputs[0], add.inputs[0])
    links.new(muly.outputs[0], add.inputs[1])
    dist = nodes.new("ShaderNodeMath")
    dist.operation = "SQRT"
    dist.location = (-700, 140)
    links.new(add.outputs[0], dist.inputs[0])

    radius = nodes.new("ShaderNodeValue")
    radius.name = "SweepRadius"
    radius.location = (-860, -140)
    radius.outputs[0].default_value = 0.0

    sub = nodes.new("ShaderNodeMath")
    sub.operation = "SUBTRACT"
    sub.location = (-480, 200)
    links.new(radius.outputs[0], sub.inputs[0])
    links.new(dist.outputs[0], sub.inputs[1])
    map_blue = nodes.new("ShaderNodeMapRange")
    map_blue.location = (-300, 200)
    map_blue.clamp = True
    map_blue.inputs["From Min"].default_value = -0.032
    map_blue.inputs["From Max"].default_value = 0.032
    map_blue.inputs["To Min"].default_value = 0.0
    map_blue.inputs["To Max"].default_value = 1.0
    links.new(sub.outputs[0], map_blue.inputs["Value"])

    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.location = (-80, 220)
    ramp.color_ramp.interpolation = "EASE"
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = hex_lin(gray_hex)
    ramp.color_ramp.elements[1].position = 0.55
    ramp.color_ramp.elements[1].color = hex_lin(blue_hex)
    links.new(map_blue.outputs["Result"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])

    # Légère variation de rugosité (plastique réel, pas uniforme).
    rough_map = nodes.new("ShaderNodeMapRange")
    rough_map.location = (-300, -110)
    rough_map.inputs["From Min"].default_value = 0.25
    rough_map.inputs["From Max"].default_value = 0.75
    rough_map.inputs["To Min"].default_value = 0.31
    rough_map.inputs["To Max"].default_value = 0.43
    links.new(noise.outputs["Fac"], rough_map.inputs["Value"])
    links.new(rough_map.outputs["Result"], bsdf.inputs["Roughness"])

    # --- Anneau/aura multicolore ---
    map_ring = nodes.new("ShaderNodeMapRange")
    map_ring.location = (-480, -140)
    map_ring.clamp = True
    map_ring.inputs["From Min"].default_value = -0.040
    map_ring.inputs["From Max"].default_value = 0.040
    map_ring.inputs["To Min"].default_value = 0.0
    map_ring.inputs["To Max"].default_value = 1.0
    links.new(sub.outputs[0], map_ring.inputs["Value"])
    t2 = nodes.new("ShaderNodeMath")
    t2.operation = "MULTIPLY"
    t2.location = (-280, -140)
    links.new(map_ring.outputs["Result"], t2.inputs[0])
    t2.inputs[1].default_value = 2.0
    t3 = nodes.new("ShaderNodeMath")
    t3.operation = "SUBTRACT"
    t3.location = (-110, -140)
    links.new(t2.outputs[0], t3.inputs[0])
    t3.inputs[1].default_value = 1.0
    tabs = nodes.new("ShaderNodeMath")
    tabs.operation = "ABSOLUTE"
    tabs.location = (60, -140)
    links.new(t3.outputs[0], tabs.inputs[0])
    tinv = nodes.new("ShaderNodeMath")
    tinv.operation = "SUBTRACT"
    tinv.location = (220, -140)
    tinv.inputs[0].default_value = 1.0
    links.new(tabs.outputs[0], tinv.inputs[1])
    pow_edge = nodes.new("ShaderNodeMath")
    pow_edge.operation = "POWER"
    pow_edge.location = (360, -140)
    links.new(tinv.outputs[0], pow_edge.inputs[0])
    pow_edge.inputs[1].default_value = 1.55

    glow = nodes.new("ShaderNodeValue")
    glow.name = "RingGlow"
    glow.label = "RingGlow"
    glow.location = (360, -360)
    glow.outputs[0].default_value = 0.0
    mulglow = nodes.new("ShaderNodeMath")
    mulglow.operation = "MULTIPLY"
    mulglow.location = (560, -220)
    links.new(pow_edge.outputs[0], mulglow.inputs[0])
    links.new(glow.outputs[0], mulglow.inputs[1])

    angle = nodes.new("ShaderNodeMath")
    angle.operation = "ARCTAN2"
    angle.location = (-900, -900)
    links.new(sep.outputs["Y"], angle.inputs[0])
    links.new(sep.outputs["X"], angle.inputs[1])
    norm = nodes.new("ShaderNodeMath")
    norm.operation = "MULTIPLY"
    norm.location = (-720, -900)
    links.new(angle.outputs[0], norm.inputs[0])
    norm.inputs[1].default_value = 1.0 / (2.0 * math.pi)
    norm2 = nodes.new("ShaderNodeMath")
    norm2.operation = "ADD"
    norm2.location = (-560, -900)
    links.new(norm.outputs[0], norm2.inputs[0])
    norm2.inputs[1].default_value = 0.5
    aura = nodes.new("ShaderNodeValToRGB")
    aura.location = (-380, -900)
    aura.color_ramp.interpolation = "EASE"
    stops = [
        (0.00, "#22d3ee"),
        (0.22, "#7c6cf6"),
        (0.44, "#ec6ab5"),
        (0.67, "#f4b95a"),
        (0.84, "#2dd4bf"),
        (1.00, "#22d3ee"),
    ]
    elements = aura.color_ramp.elements
    elements[0].position = stops[0][0]
    elements[0].color = hex_lin(stops[0][1])
    elements[1].position = stops[-1][0]
    elements[1].color = hex_lin(stops[-1][1])
    for pos, color in stops[1:-1]:
        el = elements.new(pos)
        el.color = hex_lin(color)
    links.new(norm2.outputs[0], aura.inputs["Fac"])
    if "Emission Color" in bsdf.inputs:
        links.new(aura.outputs["Color"], bsdf.inputs["Emission Color"])
        links.new(mulglow.outputs[0], bsdf.inputs["Emission Strength"])
    return mat


def animate_sweep(mat, keys_radius, keys_glow) -> None:
    nt = mat.node_tree
    radius = nt.nodes["SweepRadius"]
    glow = nt.nodes["RingGlow"]
    for t, value in keys_radius:
        radius.outputs[0].default_value = value
        radius.outputs[0].keyframe_insert("default_value", frame=frame_at(t))
    for t, value in keys_glow:
        glow.outputs[0].default_value = value
        glow.outputs[0].keyframe_insert("default_value", frame=frame_at(t))


def make_image_emission_material(name: str, image_path: Path, *, strength: float = 1.0,
                                 transparent: bool = False):
    mat, nt, out = new_material(name)
    nodes, links = nt.nodes, nt.links
    image = bpy.data.images.load(str(image_path), check_existing=True)
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = image
    tex.extension = "CLIP"
    tex.interpolation = "Linear"
    tex.location = (-420, 100)
    emis = nodes.new("ShaderNodeEmission")
    emis.location = (-60, 120)
    emis.inputs["Strength"].default_value = strength
    links.new(tex.outputs["Color"], emis.inputs["Color"])
    if transparent:
        transp = nodes.new("ShaderNodeBsdfTransparent")
        transp.location = (-60, -80)
        mix = nodes.new("ShaderNodeMixShader")
        mix.location = (260, 40)
        links.new(tex.outputs["Alpha"], mix.inputs[0])
        links.new(transp.outputs[0], mix.inputs[1])
        links.new(emis.outputs[0], mix.inputs[2])
        links.new(mix.outputs[0], out.inputs["Surface"])
        try:
            mat.surface_render_method = "BLENDED"
        except Exception:
            pass
    else:
        links.new(emis.outputs[0], out.inputs["Surface"])
    return mat


def make_badge_material(name: str, image_path: Path, strength: float = 1.3):
    mat, nt, out = new_material(name)
    nodes, links = nt.nodes, nt.links
    image = bpy.data.images.load(str(image_path), check_existing=True)
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = image
    tex.extension = "EXTEND"
    tex.interpolation = "Cubic"
    tex.location = (-440, 120)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (200, 40)
    set_socket(bsdf, "Base Color", (0.006, 0.010, 0.02, 1.0))
    set_socket(bsdf, "Metallic", 0.55)
    set_socket(bsdf, "Roughness", 0.16)
    if "Coat Weight" in bsdf.inputs:
        set_socket(bsdf, "Coat Weight", 1.0)
        set_socket(bsdf, "Coat Roughness", 0.035)
        set_socket(bsdf, "Coat IOR", 1.5)
    links.new(bsdf.outputs[0], out.inputs["Surface"])
    if "Emission Color" in bsdf.inputs:
        links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
        strength_node = nodes.new("ShaderNodeValue")
        strength_node.name = "BadgeGlow"
        strength_node.outputs[0].default_value = strength
        strength_node.location = (-80, -160)
        links.new(strength_node.outputs[0], bsdf.inputs["Emission Strength"])
    return mat


def make_emission_material(name: str, color_hex: str, strength: float = 5.0):
    mat, nt, out = new_material(name)
    emis = nt.nodes.new("ShaderNodeEmission")
    emis.inputs["Color"].default_value = hex_lin(color_hex)
    emis.inputs["Strength"].default_value = strength
    nt.links.new(emis.outputs[0], out.inputs["Surface"])
    return mat


def make_principled_material(name: str, color_hex: str, roughness: float = 0.4,
                             metallic: float = 0.0, sheen: float = 0.0, coat: float = 0.0):
    mat, nt, out = new_material(name)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    set_socket(bsdf, "Base Color", hex_lin(color_hex))
    set_socket(bsdf, "Roughness", roughness)
    set_socket(bsdf, "Metallic", metallic)
    if sheen and "Sheen Weight" in bsdf.inputs:
        set_socket(bsdf, "Sheen Weight", sheen)
    if coat and "Coat Weight" in bsdf.inputs:
        set_socket(bsdf, "Coat Weight", coat)
        set_socket(bsdf, "Coat Roughness", 0.08)
    nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
    return mat


def add_molded_finish(obj, width: float = 0.0014, segments: int = 3):
    """Biseau + normales pondérées pour un plastique injecté/imprimé crédible."""
    for poly in obj.data.polygons:
        poly.use_smooth = True
    if hasattr(obj.data, "set_sharp_from_angle"):
        try:
            obj.data.set_sharp_from_angle(angle=math.radians(42.0))
        except Exception:
            pass
    bev = obj.modifiers.new("SoftEdge", "BEVEL")
    bev.width = width
    bev.segments = segments
    bev.limit_method = "ANGLE"
    bev.angle_limit = math.radians(32.0)
    try:
        bev.harden_normals = True
    except Exception:
        pass
    try:
        wn = obj.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
        wn.keep_sharp = True
        wn.weight = 50
    except Exception:
        pass


def make_beam_material(name: str, color_hex: str, length: float, strength: float = 0.075):
    """Faisceau de lumière réaliste : cône émissif très doux, bords fondus et brume animée."""
    mat, nt, out = new_material(name)
    nodes, links = nt.nodes, nt.links
    tex = nodes.new("ShaderNodeTexCoord")
    tex.location = (-1200, 0)
    sep = nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-1000, 0)
    links.new(tex.outputs["Object"], sep.inputs["Vector"])
    mr = nodes.new("ShaderNodeMapRange")
    mr.location = (-800, 0)
    mr.clamp = True
    mr.inputs["From Min"].default_value = 0.0
    mr.inputs["From Max"].default_value = length
    mr.inputs["To Min"].default_value = 0.0
    mr.inputs["To Max"].default_value = 1.0
    links.new(sep.outputs["Z"], mr.inputs["Value"])
    sub = nodes.new("ShaderNodeMath")
    sub.operation = "SUBTRACT"
    sub.location = (-620, 80)
    sub.inputs[0].default_value = 1.0
    links.new(mr.outputs["Result"], sub.inputs[1])
    mul1 = nodes.new("ShaderNodeMath")
    mul1.operation = "MULTIPLY"
    mul1.location = (-460, 80)
    links.new(mr.outputs["Result"], mul1.inputs[0])
    links.new(sub.outputs[0], mul1.inputs[1])
    mul4 = nodes.new("ShaderNodeMath")
    mul4.operation = "MULTIPLY"
    mul4.location = (-300, 80)
    links.new(mul1.outputs[0], mul4.inputs[0])
    mul4.inputs[1].default_value = 4.0
    layer = nodes.new("ShaderNodeLayerWeight")
    layer.location = (-800, -260)
    layer.inputs["Blend"].default_value = 0.5
    invf = nodes.new("ShaderNodeMath")
    invf.operation = "SUBTRACT"
    invf.location = (-620, -260)
    invf.inputs[0].default_value = 1.0
    links.new(layer.outputs["Facing"], invf.inputs[1])
    powf = nodes.new("ShaderNodeMath")
    powf.operation = "POWER"
    powf.location = (-460, -260)
    links.new(invf.outputs[0], powf.inputs[0])
    powf.inputs[1].default_value = 3.4
    # Brume légèrement irrégulière.
    haze = nodes.new("ShaderNodeTexNoise")
    haze.inputs["Scale"].default_value = 3.5
    haze.inputs["Detail"].default_value = 4.0
    haze.inputs["Roughness"].default_value = 0.6
    haze.location = (-800, -520)
    links.new(tex.outputs["Object"], haze.inputs["Vector"])
    haze_map = nodes.new("ShaderNodeMapRange")
    haze_map.location = (-600, -520)
    haze_map.inputs["From Min"].default_value = 0.2
    haze_map.inputs["From Max"].default_value = 0.8
    haze_map.inputs["To Min"].default_value = 0.62
    haze_map.inputs["To Max"].default_value = 1.0
    links.new(haze.outputs["Fac"], haze_map.inputs["Value"])
    mul_edge = nodes.new("ShaderNodeMath")
    mul_edge.operation = "MULTIPLY"
    mul_edge.location = (-120, -160)
    links.new(mul4.outputs[0], mul_edge.inputs[0])
    links.new(powf.outputs[0], mul_edge.inputs[1])
    mul_haze = nodes.new("ShaderNodeMath")
    mul_haze.operation = "MULTIPLY"
    mul_haze.location = (40, -240)
    links.new(mul_edge.outputs[0], mul_haze.inputs[0])
    links.new(haze_map.outputs["Result"], mul_haze.inputs[1])
    val = nodes.new("ShaderNodeValue")
    val.name = "BeamStrength"
    val.outputs[0].default_value = strength
    val.location = (40, -440)
    mul_final = nodes.new("ShaderNodeMath")
    mul_final.operation = "MULTIPLY"
    mul_final.location = (220, -280)
    links.new(mul_haze.outputs[0], mul_final.inputs[0])
    links.new(val.outputs[0], mul_final.inputs[1])
    emis = nodes.new("ShaderNodeEmission")
    emis.location = (220, 120)
    emis.inputs["Color"].default_value = hex_lin(color_hex)
    emis.inputs["Strength"].default_value = 1.25
    transp = nodes.new("ShaderNodeBsdfTransparent")
    transp.location = (220, -40)
    mix = nodes.new("ShaderNodeMixShader")
    mix.location = (500, 40)
    links.new(mul_final.outputs[0], mix.inputs[0])
    links.new(transp.outputs[0], mix.inputs[1])
    links.new(emis.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], out.inputs["Surface"])
    try:
        mat.surface_render_method = "BLENDED"
    except Exception:
        pass
    return mat


def make_fade_plane(name: str, color_hex: str, depth: float, cam):
    mat, nt, out = new_material(name + "Mat")
    nodes, links = nt.nodes, nt.links
    transp = nodes.new("ShaderNodeBsdfTransparent")
    transp.location = (-100, -80)
    emis = nodes.new("ShaderNodeEmission")
    emis.location = (-100, 100)
    emis.inputs["Color"].default_value = hex_lin(color_hex)
    emis.inputs["Strength"].default_value = 1.0
    mix = nodes.new("ShaderNodeMixShader")
    mix.location = (220, 20)
    alpha = nodes.new("ShaderNodeValue")
    alpha.name = "Alpha"
    alpha.location = (-100, -260)
    alpha.outputs[0].default_value = 0.0
    links.new(alpha.outputs[0], mix.inputs[0])
    links.new(transp.outputs[0], mix.inputs[1])
    links.new(emis.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], out.inputs["Surface"])
    try:
        mat.surface_render_method = "BLENDED"
    except Exception:
        pass

    bpy.ops.mesh.primitive_plane_add(size=1.0)
    plane = bpy.context.object
    plane.name = name
    plane.data.materials.append(mat)
    plane.parent = cam
    plane.location = (0, 0, -depth)
    plane.scale = (2.6, 2.6, 1.0)
    plane.rotation_euler = (0, 0, 0)
    plane.visible_shadow = False
    return plane, alpha


def animate_alpha(alpha_node, keys) -> None:
    for t, value in keys:
        alpha_node.outputs[0].default_value = value
        alpha_node.outputs[0].keyframe_insert("default_value", frame=frame_at(t))


# ---------------------------------------------------------------------------
# Géométrie utilitaire
# ---------------------------------------------------------------------------


def mesh_object(name: str, verts, faces, material, *, smooth: bool = False):
    mesh = bpy.data.meshes.new(name + "Mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    if material:
        obj.data.materials.append(material)
    if smooth:
        for poly in mesh.polygons:
            poly.use_smooth = True
    return obj


def create_uv_disc(name: str, radius: float, z: float, material, segments: int = 96):
    verts = [(0.0, 0.0, z)]
    for i in range(96):
        angle = 2.0 * math.pi * i / 96
        verts.append((radius * math.cos(angle), radius * math.sin(angle), z))
    faces = []
    for i in range(96):
        faces.append((0, 1 + i, 1 + (i + 1) % 96))
    mesh = bpy.data.meshes.new(name + "Mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    uv_layer = mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        for loop_index in poly.loop_indices:
            vertex = mesh.vertices[mesh.loops[loop_index].vertex_index]
            uv_layer.data[loop_index].uv = (
                vertex.co.x / (2.0 * radius) + 0.5,
                vertex.co.y / (2.0 * radius) + 0.5,
            )
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(material)
    return obj


def create_flat_disc(name: str, radius: float, z: float, material, segments: int = 96):
    verts = [(0.0, 0.0, z)]
    for i in range(segments):
        angle = 2.0 * math.pi * i / segments
        verts.append((radius * math.cos(angle), radius * math.sin(angle), z))
    faces = [(0, 1 + i, 1 + (i + 1) % segments) for i in range(segments)]
    obj = mesh_object(name, verts, faces, material)
    return obj


def cylinder_between(name: str, p1, p2, radius: float, material, segments: int = 10):
    a = Vector(p1)
    b = Vector(p2)
    direction = b - a
    length = direction.length
    if length < 1e-5:
        return None
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=segments, radius=radius, depth=length, location=(a + b) * 0.5
    )
    obj = bpy.context.object
    obj.name = name
    obj.rotation_euler = direction.to_track_quat("Z", "Y").to_euler()
    obj.data.materials.append(material)
    for poly in obj.data.polygons:
        poly.use_smooth = True
    return obj


def create_leaf_mesh(name: str, length: float, width: float, material):
    rows = 14
    cols = 9
    verts = []
    for r in range(rows + 1):
        tpos = r / rows
        profile = (math.sin(math.pi * tpos) ** 0.62) if 0.0 < tpos < 1.0 else 0.0
        profile *= (1.0 - 0.18 * tpos)
        for c in range(cols):
            u = -1.0 + 2.0 * c / (cols - 1)
            x = length * tpos
            # léger rétrécissement vers la pointe et bord ondulé naturel
            wave = 0.006 * math.sin(tpos * 10.0 + u * 2.0) * (u * u)
            y = u * (width * 0.5) * profile + wave * profile
            crease = 0.015 * (1.0 - abs(u)) * profile
            z = -0.085 * tpos * tpos + crease - 0.045 * (u * u) * math.sqrt(max(profile, 0.0))
            verts.append((x, y, z))
    faces = []
    for r in range(rows):
        for c in range(cols - 1):
            a = r * cols + c
            b = r * cols + c + 1
            d = (r + 1) * cols + c
            e = (r + 1) * cols + c + 1
            faces.append((a, b, e, d))
    return mesh_object(name, verts, faces, material, smooth=True)


def create_plant(name: str, base, height: float, leaf_count: int, pot_color: str,
                 seed: int, leaf_mats):
    rng = random.Random(seed)
    bx, by, bz = base
    pot_mat = make_principled_material(name + "Pot", pot_color, roughness=0.42, metallic=0.03)
    soil_mat = make_principled_material(name + "Soil", "#120d09", roughness=0.95)
    stem_mat = make_principled_material(name + "Stem", "#31452c", roughness=0.62)
    pot_h = 0.105 if height > 0.4 else 0.09
    pot_r_top = 0.068 if height > 0.4 else 0.058
    pot_r_bot = pot_r_top * 0.74
    bpy.ops.mesh.primitive_cone_add(
        vertices=48,
        radius1=pot_r_bot,
        radius2=pot_r_top,
        depth=pot_h,
        location=(bx, by, bz + pot_h * 0.5),
    )
    pot = bpy.context.object
    pot.name = name + "Pot"
    pot.data.materials.append(pot_mat)
    for poly in pot.data.polygons:
        poly.use_smooth = True
    bevel = pot.modifiers.new("Bevel", "BEVEL")
    bevel.width = 0.004
    bevel.segments = 3
    # Rebord du pot (cerne céramique).
    bpy.ops.mesh.primitive_torus_add(
        major_radius=pot_r_top * 0.985, minor_radius=0.0065, major_segments=48, minor_segments=10,
        location=(bx, by, bz + pot_h - 0.001),
    )
    rim = bpy.context.object
    rim.name = name + "PotRim"
    rim.data.materials.append(pot_mat)
    for poly in rim.data.polygons:
        poly.use_smooth = True
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=40,
        radius=pot_r_top * 0.88,
        depth=0.008,
        location=(bx, by, bz + pot_h - 0.010),
    )
    soil = bpy.context.object
    soil.name = name + "Soil"
    soil.data.materials.append(soil_mat)

    top_z = bz + pot_h - 0.004
    for i in range(leaf_count):
        angle = (2.0 * math.pi * i / leaf_count) + rng.uniform(-0.35, 0.35)
        tier = rng.uniform(0.28, 1.0)
        reach = rng.uniform(0.025, 0.095) * (0.75 + 0.45 * tier)
        stem_base = (
            bx + rng.uniform(-0.02, 0.02),
            by + rng.uniform(-0.02, 0.02),
            top_z - rng.uniform(0.0, 0.055),
        )
        stem_top = (
            bx + math.cos(angle) * reach * 0.62,
            by + math.sin(angle) * reach * 0.62,
            bz + pot_h + height * tier * rng.uniform(0.72, 1.0),
        )
        cylinder_between(f"{name}Stem{i}", stem_base, stem_top, 0.0020, stem_mat, 8)
        leaf_len = rng.uniform(0.13, 0.20) * (0.78 + 0.32 * tier)
        leaf_wid = rng.uniform(0.060, 0.088) * (0.80 + 0.28 * tier)
        leaf = create_leaf_mesh(f"{name}Leaf{i}", leaf_len, leaf_wid, rng.choice(leaf_mats))
        leaf.location = stem_top
        pitch = math.radians(rng.uniform(10, 52))
        roll = math.radians(rng.uniform(-24, 24))
        leaf.rotation_euler = (roll, pitch, angle)


def create_cyclorama(material):
    xs = [-2.8 + 5.6 * i / 14 for i in range(15)]
    profile = []
    for y in (-2.4, -1.6, -0.8, 0.0, 0.4, 0.65):
        profile.append((y, -0.02))
    radius = 0.60
    center_y, center_z = 0.65, 0.58
    for i in range(1, 12):
        ang = (math.pi / 2) * i / 12
        profile.append((center_y + radius * math.sin(ang), center_z - radius * math.cos(ang)))
    profile.append((center_y + radius, center_z))
    for z in (0.85, 1.15, 1.5, 1.9, 2.35):
        profile.append((center_y + radius, z))
    verts = []
    for x in xs:
        for y, z in profile:
            verts.append((x, y, z))
    n = len(profile)
    faces = []
    for xi in range(len(xs) - 1):
        for pi in range(n - 1):
            a = xi * n + pi
            b = (xi + 1) * n + pi
            c = (xi + 1) * n + pi + 1
            d = xi * n + pi + 1
            faces.append((a, b, c, d))
    return mesh_object("Cyclorama", verts, faces, material, smooth=True)


def create_plant(name: str, base, height: float, leaf_count: int, pot_color: str,
                 seed: int, leaf_mats):
    rng = random.Random(seed)
    bx, by, bz = base
    pot_mat = make_principled_material(name + "Pot", pot_color, roughness=0.5, metallic=0.05)
    soil_mat = make_principled_material(name + "Soil", "#16110d", roughness=0.95)
    stem_mat = make_principled_material(name + "Stem", "#2b4a30", roughness=0.6)
    pot_h = 0.105 if height > 0.4 else 0.088
    pot_r_top = 0.066 if height > 0.4 else 0.055
    bpy.ops.mesh.primitive_cone_add(
        vertices=36,
        radius1=pot_r_top * 0.72,
        radius2=pot_r_top,
        depth=pot_h,
        location=(bx, by, bz + pot_h * 0.5),
    )
    pot = bpy.context.object
    pot.name = name + "Pot"
    pot.data.materials.append(pot_mat)
    for poly in pot.data.polygons:
        poly.use_smooth = True
    bevel = pot.modifiers.new("Bevel", "BEVEL")
    bevel.width = 0.004
    bevel.segments = 2
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=32,
        radius=pot_r_top * 0.88,
        depth=0.008,
        location=(bx, by, bz + pot_h - 0.012),
    )
    soil = bpy.context.object
    soil.name = name + "Soil"
    soil.data.materials.append(soil_mat)

    top_z = bz + pot_h - 0.006
    for i in range(leaf_count):
        angle = (2.0 * math.pi * i / leaf_count) + rng.uniform(-0.28, 0.28)
        tier = rng.uniform(0.40, 1.0)
        reach = rng.uniform(0.035, 0.105) * (0.8 + 0.3 * tier)
        stem_base = (bx + rng.uniform(-0.025, 0.025), by + rng.uniform(-0.025, 0.025), top_z - rng.uniform(0.0, 0.05))
        stem_top = (
            bx + math.cos(angle) * reach * 0.55,
            by + math.sin(angle) * reach * 0.55,
            bz + pot_h + height * tier * rng.uniform(0.76, 1.0),
        )
        cylinder_between(f"{name}Stem{i}", stem_base, stem_top, 0.0022, stem_mat, 8)
        leaf_len = rng.uniform(0.125, 0.19) * (0.80 + 0.30 * tier)
        leaf_wid = rng.uniform(0.055, 0.082) * (0.82 + 0.22 * tier)
        leaf = create_leaf_mesh(f"{name}Leaf{i}", leaf_len, leaf_wid, rng.choice(leaf_mats))
        leaf.location = stem_top
        pitch = math.radians(rng.uniform(12, 46))
        roll = math.radians(rng.uniform(-18, 18))
        leaf.rotation_euler = (roll, pitch, angle)


def create_slat_screen(material):
    """Claustra mural en bois : lattes verticales biseautées, éclairage rasant."""
    slat_w = 0.036
    gap = 0.026
    step = slat_w + gap
    count = 42
    total = count * step
    start_x = -total * 0.5 + slat_w * 0.5
    for i in range(count):
        x = start_x + i * step
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(x, 0.62, 0.36))
        slat = bpy.context.object
        slat.name = f"Slat{i:02d}"
        slat.scale = (slat_w, 0.032, 0.76)
        slat.data.materials.append(material)
        bev = slat.modifiers.new("Bevel", "BEVEL")
        bev.width = 0.004
        bev.segments = 2
        for poly in slat.data.polygons:
            poly.use_smooth = True


def make_wood_material(name: str):
    mat, nt, out = new_material(name)
    nodes, links = nt.nodes, nt.links
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (300, 0)
    set_socket(bsdf, "Roughness", 0.52)
    set_socket(bsdf, "Metallic", 0.0)
    links.new(bsdf.outputs[0], out.inputs["Surface"])
    tex = nodes.new("ShaderNodeTexCoord")
    tex.location = (-900, 0)
    mapping = nodes.new("ShaderNodeMapping")
    mapping.location = (-720, 0)
    mapping.inputs["Scale"].default_value = (1.0, 1.0, 0.18)
    links.new(tex.outputs["Object"], mapping.inputs["Vector"])
    wave = nodes.new("ShaderNodeTexWave")
    wave.wave_type = "BANDS"
    wave.bands_direction = "X"
    wave.inputs["Scale"].default_value = 5.5
    wave.inputs["Distortion"].default_value = 7.0
    wave.inputs["Detail"].default_value = 3.0
    wave.inputs["Detail Scale"].default_value = 1.6
    wave.location = (-480, 120)
    links.new(mapping.outputs["Vector"], wave.inputs["Vector"])
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.location = (-220, 140)
    ramp.color_ramp.elements[0].position = 0.18
    ramp.color_ramp.elements[0].color = hex_lin("#241712")
    ramp.color_ramp.elements[1].position = 0.82
    ramp.color_ramp.elements[1].color = hex_lin("#634532")
    links.new(wave.outputs["Fac"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.12
    bump.inputs["Distance"].default_value = 0.001
    bump.location = (-220, -180)
    links.new(wave.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def make_floor_material(name: str):
    mat, nt, out = new_material(name)
    nodes, links = nt.nodes, nt.links
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (320, 0)
    set_socket(bsdf, "Base Color", hex_lin("#060c15"))
    set_socket(bsdf, "Roughness", 0.34)
    set_socket(bsdf, "Metallic", 0.15)
    if "Coat Weight" in bsdf.inputs:
        set_socket(bsdf, "Coat Weight", 0.25)
        set_socket(bsdf, "Coat Roughness", 0.14)
    links.new(bsdf.outputs[0], out.inputs["Surface"])
    tex = nodes.new("ShaderNodeTexCoord")
    tex.location = (-800, -120)
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 18.0
    noise.inputs["Detail"].default_value = 6.0
    noise.inputs["Roughness"].default_value = 0.62
    noise.location = (-600, -120)
    links.new(tex.outputs["Object"], noise.inputs["Vector"])
    rough = nodes.new("ShaderNodeMapRange")
    rough.location = (-360, -60)
    rough.inputs["From Min"].default_value = 0.25
    rough.inputs["From Max"].default_value = 0.75
    rough.inputs["To Min"].default_value = 0.26
    rough.inputs["To Max"].default_value = 0.44
    links.new(noise.outputs["Fac"], rough.inputs["Value"])
    links.new(rough.outputs["Result"], bsdf.inputs["Roughness"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.08
    bump.inputs["Distance"].default_value = 0.0008
    bump.location = (-360, -260)
    links.new(noise.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def create_cone_beam(name: str, source, target, radius_source: float, radius_target: float,
                     material, segments: int = 64):
    a = Vector(source)
    b = Vector(target)
    direction = b - a
    length = direction.length
    verts = []
    for z, radius in ((0.0, radius_source), (length, radius_target)):
        for i in range(segments):
            ang = 2.0 * math.pi * i / segments
            verts.append((radius * math.cos(ang), radius * math.sin(ang), z))
    faces = []
    for i in range(segments):
        j = (i + 1) % segments
        faces.append((i, j, segments + j, segments + i))
    obj = mesh_object(name, verts, faces, material, smooth=True)
    obj.location = a
    obj.rotation_euler = direction.to_track_quat("Z", "Y").to_euler()
    obj.visible_shadow = False
    return obj, length


def look_at_quat(location, target):
    direction = Vector(target) - Vector(location)
    return direction.to_track_quat("-Z", "Y").to_euler()


# ---------------------------------------------------------------------------
# Construction / rendu
# ---------------------------------------------------------------------------


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["preview", "render"], default="preview")
    parser.add_argument("--out", default=str(HERE / "preview"))
    parser.add_argument("--frames", default="")
    parser.add_argument("--scale", type=int, default=100)
    args = parser.parse_args(argv)
    out_dir = Path(args.out)
    if not out_dir.is_absolute():
        out_dir = (HERE / out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    random.seed(23)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = args.scale
    scene.render.fps = FPS
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.film_transparent = False
    scene.frame_start = FRAME_START
    scene.frame_end = FRAME_END
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0
    try:
        scene.eevee.taa_render_samples = 10
        scene.eevee.use_shadows = True
        scene.eevee.shadow_ray_count = 1
        scene.eevee.shadow_step_count = 4
        scene.eevee.use_raytracing = True
        scene.eevee.ray_tracing_method = "SCREEN"
        ro = scene.eevee.ray_tracing_options
        for attr, val in (
            ("resolution_scale", "0.35"),
            ("screen_trace_quality", 0.25),
            ("screen_trace_thickness", 0.3),
            ("trace_max_roughness", 0.45),
            ("use_denoise", False),
        ):
            try:
                setattr(ro, attr, val)
            except Exception:
                pass
    except Exception:
        pass
    try:
        scene.render.use_motion_blur = False
    except Exception:
        pass
    scene.render.use_file_extension = True

    # ------------------------------ Monde / studio ------------------------------
    world = bpy.data.worlds.new("MilesStudioWorld")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = hex_lin("#02060d")
    bg.inputs[1].default_value = 0.22
    scene.world = world

    # Bloom léger (rendu "caméra").
    try:
        ng = bpy.data.node_groups.new("MilesComp", "CompositorNodeTree")
        ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
        rl = ng.nodes.new("CompositorNodeRLayers")
        rl.location = (-420, 0)
        gl = ng.nodes.new("CompositorNodeGlare")
        gl.location = (-100, 0)
        gl.inputs["Type"].default_value = "Bloom"
        gl.inputs["Quality"].default_value = "High"
        gl.inputs["Threshold"].default_value = 1.0
        gl.inputs["Strength"].default_value = 0.30
        gl.inputs["Size"].default_value = 0.45
        gout = ng.nodes.new("NodeGroupOutput")
        gout.location = (220, 0)
        ng.links.new(rl.outputs["Image"], gl.inputs["Image"])
        ng.links.new(gl.outputs[0], gout.inputs[0])
        scene.compositing_node_group = ng
        scene.use_nodes = True
    except Exception as exc:
        print("COMPOSITOR_SKIP", exc)

    cyc_mat = make_floor_material("CycloramaMat")
    create_cyclorama(cyc_mat)
    wood_mat = make_wood_material("SlatWood")
    create_slat_screen(wood_mat)

    # Plantes de studio réalistes (feuilles vernissées, pots céramique).
    leaf_mats = [
        make_principled_material("LeafDark", "#0d3324", roughness=0.34, sheen=0.16, coat=0.28),
        make_principled_material("LeafMid", "#144936", roughness=0.31, sheen=0.18, coat=0.32),
        make_principled_material("LeafLight", "#1c5c43", roughness=0.29, sheen=0.18, coat=0.35),
    ]
    create_plant("PlantLeft", (-0.50, 0.40, -0.02), 0.52, 26, "#1a222c", 41, leaf_mats)
    create_plant("PlantRight", (0.53, 0.36, -0.02), 0.42, 22, "#8b6650", 57, leaf_mats)
    create_plant("PlantBack", (0.04, 0.58, -0.02), 0.46, 18, "#202b36", 73, leaf_mats)

    # Socle en pierre sombre / céramique avec liseré laiton (pas de néon).
    pedestal_mat = make_principled_material("PedestalMat", "#111924", roughness=0.26, metallic=0.28, coat=0.25)
    bpy.ops.mesh.primitive_cylinder_add(vertices=128, radius=0.245, depth=0.028, location=(0, 0, -0.014))
    pedestal = bpy.context.object
    pedestal.name = "Pedestal"
    pedestal.data.materials.append(pedestal_mat)
    for poly in pedestal.data.polygons:
        poly.use_smooth = True
    bev = pedestal.modifiers.new("Bevel", "BEVEL")
    bev.width = 0.0055
    bev.segments = 4
    brass_mat = make_principled_material("BrassMat", "#b28c5a", roughness=0.24, metallic=1.0)
    bpy.ops.mesh.primitive_torus_add(
        major_radius=0.2435, minor_radius=0.0013, major_segments=128, minor_segments=10,
        location=(0, 0, -0.0012),
    )
    ped_ring = bpy.context.object
    ped_ring.name = "PedestalBrassRing"
    ped_ring.data.materials.append(brass_mat)
    for poly in ped_ring.data.polygons:
        poly.use_smooth = True

    # ------------------------------ Boîte + couvercle aplati ------------------------------
    box_rig = bpy.data.objects.new("BoxRig", None)
    scene.collection.objects.link(box_rig)

    box = apply_stl_import(BOX_STL, "Box")
    lid = apply_stl_import(LID_STL, "Lid")
    # Aplatir le dessus du couvercle : le disque surélevé (z=69mm) et le logo M
    # gravé sont ramenés au plan z=64mm, sans superposition de logo.
    for vertex in lid.data.vertices:
        if vertex.co.z > LID_TOP:
            vertex.co.z = LID_TOP
    lid.data.update()
    box_mat = make_sweep_material("BoxSweep", "#8791a0", "#0f46b8")
    lid_mat = make_sweep_material("LidSweep", "#96a0ae", "#1554d0")
    box.data.materials.append(box_mat)
    lid.data.materials.append(lid_mat)
    add_molded_finish(box, width=0.0016, segments=3)
    add_molded_finish(lid, width=0.0014, segments=3)
    # Cache central proprement à plat (recouvre les restes du relief gravé).
    cap = create_flat_disc("LidFlatCap", 0.0306, LID_TOP + 0.00025, lid_mat, 128)
    cap.parent = box_rig
    add_molded_finish(cap, width=0.0005, segments=2)
    box.parent = box_rig
    lid.parent = box_rig

    # Intérieur sombre visible dans les fentes / l'ouverture avant.
    dark_inner_mat = make_principled_material("DarkInner", "#03050a", roughness=0.72)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 0.0585))
    inner_plate = bpy.context.object
    inner_plate.name = "InnerDarkPlate"
    inner_plate.scale = (0.175, 0.175, 0.002)
    inner_plate.data.materials.append(dark_inner_mat)
    inner_plate.parent = box_rig
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, -0.096, 0.031))
    inner_front = bpy.context.object
    inner_front.name = "InnerFrontDark"
    inner_front.scale = (0.14, 0.006, 0.05)
    inner_front.data.materials.append(dark_inner_mat)
    inner_front.parent = box_rig
    # Vitre fumée discrète devant l'ouverture avant (reflets réalistes).
    glass_mat = make_principled_material("FrontSmokedGlass", "#0a1320", roughness=0.10, metallic=0.55, coat=0.6)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, -0.0986, 0.031))
    front_glass = bpy.context.object
    front_glass.name = "FrontGlass"
    front_glass.scale = (0.132, 0.0012, 0.036)
    front_glass.data.materials.append(glass_mat)
    front_glass.parent = box_rig

    # Rotation continue type plateau tournant (la boîte tourne doucement).
    def box_angle(t: float) -> float:
        return 28.0 - 4.8 * t

    for i in range(201):
        tt = i * (DURATION / 200.0)
        box_rig.rotation_euler = (0.0, 0.0, math.radians(box_angle(tt)))
        box_rig.keyframe_insert("rotation_euler", frame=frame_at(tt))

    sweep_radius_keys = [
        (0.0, 0.0),
        (5.08, 0.0),
        (IMPACT_T, 0.018),
        (5.35, 0.085),
        (5.75, 0.23),
        (6.15, 0.44),
        (10.0, 0.44),
    ]
    sweep_glow_keys = [
        (0.0, 0.0),
        (5.08, 0.0),
        (5.17, 1.65),
        (5.55, 0.75),
        (6.15, 0.28),
        (6.8, 0.0),
        (10.0, 0.0),
    ]
    animate_sweep(lid_mat, sweep_radius_keys, sweep_glow_keys)
    animate_sweep(box_mat, sweep_radius_keys, sweep_glow_keys)

    # ------------------------------ Faisceau lumineux continu ------------------------------
    lamp_pos = (0.76, 0.20, 1.16)
    beam_target = (0.0, 0.0, 0.05)
    beam_mat = make_beam_material("BeamMat", "#eaf3ff", 1.40, strength=0.070)
    beam_obj, beam_len = create_cone_beam(
        "StudioBeam", lamp_pos, beam_target, 0.010, 0.145, beam_mat
    )
    beam_outer_mat = make_beam_material("BeamOuterMat", "#d8e9ff", 1.40, strength=0.026)
    create_cone_beam("StudioBeamHalo", lamp_pos, beam_target, 0.020, 0.255, beam_outer_mat)
    spot_data = bpy.data.lights.new("StudioBeamSpot", "SPOT")
    spot_data.energy = 8.0
    spot_data.spot_size = math.radians(14.0)
    spot_data.spot_blend = 0.70
    spot_data.color = (0.82, 0.90, 1.0)
    spot_data.shadow_soft_size = 0.07
    spot = bpy.data.objects.new("StudioBeamSpot", spot_data)
    scene.collection.objects.link(spot)
    spot.location = lamp_pos
    spot.rotation_euler = look_at_quat(lamp_pos, beam_target)

    # Poussières lumineuses dans le faisceau.
    dust_mat = make_emission_material("DustMat", "#eaf3ff", strength=1.5)
    rng_dust = random.Random(91)
    src_v = Vector(lamp_pos)
    tgt_v = Vector(beam_target)
    for i in range(22):
        tt = rng_dust.uniform(0.2, 0.9)
        center = src_v.lerp(tgt_v, tt)
        radius = 0.010 + (0.145 - 0.010) * tt
        r = radius * rng_dust.uniform(0.0, 0.72)
        ang = rng_dust.uniform(0.0, 2 * math.pi)
        base_pos = center + Vector((math.cos(ang) * r, math.sin(ang) * r, rng_dust.uniform(-0.015, 0.015)))
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=0.0005)
        mote = bpy.context.object
        mote.name = f"Dust{i:02d}"
        mote.data.materials.append(dust_mat)
        drift = Vector((rng_dust.uniform(-0.012, 0.012), rng_dust.uniform(-0.012, 0.012), rng_dust.uniform(-0.008, 0.008)))
        for step, phase in ((0.0, 0.0), (2.5, 1.0), (5.0, -1.0), (7.5, 0.7), (10.0, 0.0)):
            mote.location = base_pos + drift * phase
            mote.keyframe_insert("location", frame=frame_at(step))

    # ------------------------------ Lumières studio ------------------------------
    def add_area(name, loc, target, energy, size, color=(1.0, 1.0, 1.0), size_y=None):
        data = bpy.data.lights.new(name, "AREA")
        data.energy = energy
        if size_y is not None:
            data.shape = "RECTANGLE"
            data.size = size
            data.size_y = size_y
        else:
            data.size = size
        data.color = color
        obj = bpy.data.objects.new(name, data)
        scene.collection.objects.link(obj)
        obj.location = loc
        obj.rotation_euler = look_at_quat(loc, target)
        return obj

    add_area("KeyWarm", (-0.66, -0.78, 0.98), (0, 0, 0.04), 13.0, 1.0, (1.0, 0.94, 0.86))
    add_area("FillCool", (0.90, -0.46, 0.60), (0, 0, 0.04), 3.2, 0.9, (0.55, 0.72, 1.0))
    add_area("RimStrip", (0.20, 0.54, 0.74), (0, 0, 0.05), 7.0, 0.16, (0.52, 0.76, 1.0), size_y=0.72)
    add_area("TopSoft", (0.0, -0.05, 1.12), (0, 0, 0.06), 1.5, 0.8, (0.92, 0.96, 1.0))
    add_area("FrontFill", (-0.12, -0.95, 0.25), (0, 0, 0.03), 1.6, 0.8, (0.84, 0.90, 1.0))
    # Lavis du fond (mur + claustra + plantes).
    add_area("WallWashCool", (-0.9, 0.15, 1.1), (-0.35, 1.2, 0.75), 5.5, 1.0, (0.24, 0.44, 0.95))
    add_area("WallWashWarm", (0.95, 0.05, 0.68), (0.35, 1.2, 0.45), 3.6, 0.8, (1.0, 0.50, 0.26))
    # Petite lumière pratique chaude derrière la plante de gauche (bokeh d'ambiance).
    pract_data = bpy.data.lights.new("PracticalWarm", "POINT")
    pract_data.color = (1.0, 0.56, 0.28)
    pract_data.energy = 1.6
    pract_data.shadow_soft_size = 0.05
    pract = bpy.data.objects.new("PracticalWarm", pract_data)
    scene.collection.objects.link(pract)
    pract.location = (-0.78, 0.55, 0.36)

    # Lumières multicolores de l'aura autour du logo.
    aura_specs = [
        ("AuraCyan", "#22d3ee", (0.050, 0.0, 0.086)),
        ("AuraMagenta", "#f472b6", (-0.025, 0.043, 0.086)),
        ("AuraGold", "#fbbf24", (-0.025, -0.043, 0.086)),
    ]
    aura_lights = []
    for name, color_hex, loc in aura_specs:
        data = bpy.data.lights.new(name, "POINT")
        data.color = hex_lin(color_hex)[:3]
        data.energy = 0.0
        data.shadow_soft_size = 0.02
        obj = bpy.data.objects.new(name, data)
        scene.collection.objects.link(obj)
        obj.location = loc
        aura_lights.append((data, name))
    aura_energy_keys = [
        (0.0, 0.0), (5.08, 0.0), (5.18, 0.16), (5.36, 0.30), (5.75, 0.14),
        (6.2, 0.05), (DETACH_T, 0.04), (6.78, 0.20), (7.15, 0.10), (7.4, 0.0), (10.0, 0.0),
    ]
    for data, _name in aura_lights:
        for t, value in aura_energy_keys:
            data.energy = value
            data.keyframe_insert("energy", frame=frame_at(t))

    # ------------------------------ Caméra ------------------------------
    cam_data = bpy.data.cameras.new("Camera")
    cam_data.lens = 45
    cam_data.sensor_width = 36
    cam_data.clip_start = 0.01
    cam_data.clip_end = 50.0
    cam_data.dof.use_dof = True
    cam_data.dof.aperture_fstop = 2.4
    focus_empty = bpy.data.objects.new("FocusTarget", None)
    scene.collection.objects.link(focus_empty)
    focus_empty.location = (0.0, 0.0, 0.048)
    cam_data.dof.focus_object = focus_empty
    cam = bpy.data.objects.new("Camera", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam

    # Trajectoire fluide (Hermite) + micro-mouvements caméra à l'épaule, amortis avant la transition.
    cam_base = [
        (0.0, Vector((1.04, -1.20, 0.49)), Vector((0.0, 0.0, 0.090))),
        (1.6, Vector((0.91, -1.05, 0.475)), Vector((0.0, 0.0, 0.080))),
        (2.9, Vector((0.66, -0.78, 0.452)), Vector((0.0, 0.0, 0.065))),
        (4.0, Vector((0.465, -0.585, 0.402)), Vector((0.0, 0.0, 0.054))),
        (5.05, Vector((0.345, -0.442, 0.356)), Vector((0.0, 0.0, 0.050))),
        (10.0, Vector((0.345, -0.442, 0.356)), Vector((0.0, 0.0, 0.050))),
    ]

    def hermite_channel(keys, tpos):
        for i in range(len(keys) - 1):
            t0, p0 = keys[i]
            t1, p1 = keys[i + 1]
            if t0 <= tpos <= t1 or i == len(keys) - 2:
                span = max(1e-5, t1 - t0)
                u = max(0.0, min(1.0, (tpos - t0) / span))
                if i == 0:
                    m0 = (keys[1][1] - keys[0][1]) / max(1e-5, keys[1][0] - keys[0][0]) * 0.55
                else:
                    m0 = (keys[i + 1][1] - keys[i - 1][1]) / max(1e-5, keys[i + 1][0] - keys[i - 1][0])
                if i + 1 == len(keys) - 1:
                    m1 = Vector((0.0, 0.0, 0.0))
                else:
                    m1 = (keys[i + 2][1] - keys[i][1]) / max(1e-5, keys[i + 2][0] - keys[i][0])
                h00 = 2 * u**3 - 3 * u**2 + 1
                h10 = u**3 - 2 * u**2 + u
                h01 = -2 * u**3 + 3 * u**2
                h11 = u**3 - u**2
                return h00 * p0 + h10 * span * m0 + h01 * p1 + h11 * span * m1
        return keys[-1][1]

    loc_keys = [(k[0], k[1]) for k in cam_base]
    tgt_keys = [(k[0], k[2]) for k in cam_base]
    for f in range(FRAME_START, FRAME_END + 1):
        tt = (f - 1) / FPS
        loc = hermite_channel(loc_keys, tt)
        tgt = hermite_channel(tgt_keys, tt)
        if tt < 6.4:
            fade = 1.0 if tt < 5.65 else max(0.0, 1.0 - smoothstep((tt - 5.65) / 0.75))
            hand = Vector((
                0.0030 * math.sin(2 * math.pi * 0.13 * tt + 0.3),
                0.0022 * math.sin(2 * math.pi * 0.09 * tt + 1.1),
                0.0018 * math.sin(2 * math.pi * 0.17 * tt + 2.0),
            )) * fade
            tgt_hand = Vector((
                0.0032 * math.sin(2 * math.pi * 0.07 * tt + 0.8),
                0.0016 * math.sin(2 * math.pi * 0.11 * tt + 2.2),
                0.0018 * math.sin(2 * math.pi * 0.05 * tt + 0.2),
            )) * fade
            loc = loc + hand
            tgt = tgt + tgt_hand
            if tt >= IMPACT_T:
                dt = tt - IMPACT_T
                amp = 0.0017 * math.exp(-dt / 0.10)
                loc = loc + Vector((
                    amp * math.sin(2 * math.pi * 17.0 * dt),
                    0.7 * amp * math.sin(2 * math.pi * 13.0 * dt + 0.5),
                    0.9 * amp * math.cos(2 * math.pi * 19.0 * dt),
                ))
        cam.location = loc
        cam.rotation_euler = look_at_quat(loc, tgt)
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_euler", frame=f)
    final_loc = cam_base[-1][1]
    final_tgt = cam_base[-1][2]
    cam.location = final_loc
    cam.rotation_euler = look_at_quat(final_loc, final_tgt)

    # Mise au point : bokeh studio au début, puis netteté progressive avant la transition.
    for t, fstop in ((0.0, 2.3), (4.6, 2.6), (5.1, 2.8), (6.0, 2.8), (6.35, 8.0), (6.75, 32.0), (7.0, 128.0)):
        cam_data.dof.aperture_fstop = fstop
        cam_data.dof.keyframe_insert("aperture_fstop", frame=frame_at(t))
    cam_data.dof.use_dof = True
    cam_data.dof.keyframe_insert("use_dof", frame=frame_at(7.0))
    cam_data.dof.use_dof = False
    cam_data.dof.keyframe_insert("use_dof", frame=frame_at(7.05))
    cam_data.dof.use_dof = True

    # ------------------------------ Médaillon 3D ------------------------------
    root = bpy.data.objects.new("MedallionRoot", None)
    scene.collection.objects.link(root)
    root.empty_display_size = 0.02
    root.location = (0.0, 0.0, 0.78)

    metal = make_principled_material("MedallionMetal", "#0b121e", roughness=0.18, metallic=1.0)
    badge_mat = make_badge_material("MedallionBadge", BADGE_TEX, strength=1.35)

    bpy.ops.mesh.primitive_cylinder_add(vertices=128, radius=0.0294, depth=0.0062, location=(0, 0, 0))
    body = bpy.context.object
    body.name = "MedallionBody"
    body.location = (0, 0, 0.0031)
    body.data.materials.append(metal)
    for poly in body.data.polygons:
        poly.use_smooth = True
    mod = body.modifiers.new("Bevel", "BEVEL")
    mod.width = 0.0010
    mod.segments = 3
    try:
        mod.harden_normals = True
    except Exception:
        pass
    body.parent = root

    top_disc = create_uv_disc("MedallionTop", 0.0285, 0.00668, badge_mat)
    top_disc.parent = root

    bpy.ops.mesh.primitive_torus_add(
        major_radius=0.02915, minor_radius=0.00085, major_segments=128, minor_segments=12,
        location=(0, 0, 0.0060),
    )
    ring = bpy.context.object
    ring.name = "MedallionBezel"
    ring.data.materials.append(metal)
    for poly in ring.data.polygons:
        poly.use_smooth = True
    ring.parent = root

    point_data = bpy.data.lights.new("MedallionLight", "POINT")
    point_data.color = (0.15, 0.8, 1.0)
    point_data.energy = 0.0
    point_data.shadow_soft_size = 0.03
    point_light = bpy.data.objects.new("MedallionLight", point_data)
    scene.collection.objects.link(point_light)
    point_light.parent = root
    point_light.location = (0, 0, 0.035)

    def key_root(t, z=None, rot_z=None, rot_x=None, rot_y=None, scale=None):
        f = frame_at(t)
        if z is not None:
            root.location.z = z
            root.keyframe_insert("location", frame=f)
        if rot_z is not None or rot_x is not None or rot_y is not None:
            root.rotation_mode = "XYZ"
            if rot_z is not None:
                root.rotation_euler.z = math.radians(rot_z)
            if rot_x is not None:
                root.rotation_euler.x = math.radians(rot_x)
            if rot_y is not None:
                root.rotation_euler.y = math.radians(rot_y)
            root.keyframe_insert("rotation_euler", frame=f)
        if scale is not None:
            root.scale = (scale, scale, scale)
            root.keyframe_insert("scale", frame=f)

    def box_delta(tt: float) -> float:
        return box_angle(tt) - box_angle(IMPACT_T)

    root_keys = [
        (0.0, 0.78, 58, 14, -8, 1.0),
        (1.55, 0.78, 54, 13, -7, 1.0),
        (1.85, 0.44, 42, 10, -5, 1.0),
        (3.0, 0.25, 24, 6, -3, 1.0),
        (4.0, 0.125, 9, 2.2, -1, 1.0),
        (4.72, 0.094, 3.5, 0.8, 0, 1.0),
        (4.98, 0.084, 1.5, 0.4, 0, 1.0),
        (5.10, 0.080, 0.4, 0, 0, 1.0),
        (IMPACT_T, SEAT_Z, 0, 0, 0, 1.0),
        (5.20, SEAT_Z + 0.0032, box_delta(5.20), 0, 0, 1.0),
        (5.25, SEAT_Z, box_delta(5.25), 0, 0, 1.0),
    ]
    for tt in (5.45, 5.75, 6.05, 6.35, DETACH_T):
        root_keys.append((tt, SEAT_Z, box_delta(tt), 0, 0, 1.0))
    for tt, zz, spin, rx, sc in (
        (6.75, 0.072, 8, 1.0, 1.02),
        (6.95, 0.086, 55, 6.0, 1.01),
        (7.15, 0.095, 108, 5.0, 0.99),
        (7.40, 0.100, 150, 2.0, 0.90),
        (7.55, 0.102, 172, 0, 0.72),
        (7.72, 0.103, 198, 0, 0.38),
        (7.92, 0.103, 220, 0, 0.02),
        (10.0, 0.103, 220, 0, 0.01),
    ):
        root_keys.append((tt, zz, box_delta(tt) + spin, rx, 0, sc))
    for t, z, rz, rx, ry, sc in root_keys:
        key_root(t, z=z, rot_z=rz, rot_x=rx, rot_y=ry, scale=sc)

    light_keys = [
        (0.0, 0.0), (1.85, 0.0), (2.6, 0.04), (4.0, 0.06), (5.08, 0.08),
        (IMPACT_T, 0.26), (5.45, 0.12), (6.1, 0.05), (DETACH_T, 0.04), (6.75, 0.20),
        (7.0, 0.09), (7.15, 0.0), (10.0, 0.0),
    ]
    for t, value in light_keys:
        point_data.energy = value
        point_data.keyframe_insert("energy", frame=frame_at(t))

    badge_glow = badge_mat.node_tree.nodes["BadgeGlow"]
    for t, value in [
        (0.0, 1.35), (5.08, 1.35), (IMPACT_T, 3.0), (6.1, 1.7), (DETACH_T, 1.7),
        (6.78, 4.0), (7.15, 2.4),
    ]:
        badge_glow.outputs[0].default_value = value
        badge_glow.outputs[0].keyframe_insert("default_value", frame=frame_at(t))

    # ------------------------------ Étincelles d'emboîtement ------------------------------
    spark_mat = make_emission_material("SparkMat", "#bff4ff", strength=4.0)
    for i in range(18):
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=0.0014)
        spark = bpy.context.object
        spark.name = f"Spark{i:02d}"
        spark.data.materials.append(spark_mat)
        ang = 2 * math.pi * i / 18 + random.uniform(-0.2, 0.2)
        speed = random.uniform(0.16, 0.34)
        vz = random.uniform(0.10, 0.24)
        r0 = 0.028
        for t in (0.0, 5.10):
            spark.scale = (0.0, 0.0, 0.0)
            spark.location = (0, 0, 0.07)
            spark.keyframe_insert("scale", frame=frame_at(t))
            spark.keyframe_insert("location", frame=frame_at(t))
        for tl in (0.0, 0.05, 0.12, 0.22, 0.34, 0.48, 0.65, 0.85):
            r = r0 + speed * tl
            z = 0.070 + vz * tl - 1.15 * tl * tl
            scale = max(0.0, 1.0 - tl / 0.85) * random.uniform(0.7, 1.15)
            spark.location = (math.cos(ang) * r, math.sin(ang) * r, z)
            spark.scale = (scale, scale, scale)
            f = frame_at(IMPACT_T + tl)
            spark.keyframe_insert("location", frame=f)
            spark.keyframe_insert("scale", frame=f)
        spark.scale = (0.0, 0.0, 0.0)
        spark.keyframe_insert("scale", frame=frame_at(6.4))

    # ------------------------------ Plan transitoire -> logo UI ------------------------------
    ui_mat = make_image_emission_material("UiLogoMat", LOGO_TILE, strength=1.0, transparent=True)
    bpy.ops.mesh.primitive_plane_add(size=1.0)
    ui_logo = bpy.context.object
    ui_logo.name = "UiLogoPlane"
    ui_logo.data.materials.append(ui_mat)
    ui_logo.parent = cam
    ui_logo.visible_shadow = False

    depth = 0.12
    world_width = depth * cam_data.sensor_width / cam_data.lens
    world_height = world_width * 1080.0 / 1920.0
    final_size = UI_TARGET_SIZE / 1920.0 * world_width
    final_x = ((UI_TARGET_X / 1920.0) * 2.0 - 1.0) * world_width * 0.5
    final_y = (1.0 - (UI_TARGET_Y / 1080.0) * 2.0) * world_height * 0.5

    # Position écran du médaillon au moment du fondu/morphose.
    scene.frame_set(frame_at(CROSS_T))
    bpy.context.view_layer.update()
    cam_world = cam.matrix_world.copy()
    cam_inv = cam_world.inverted()
    cross_z = 0.100 + 0.006
    med_world = Vector((0.0, 0.0, cross_z))
    cam_space = cam_inv @ med_world
    med_depth = -cam_space.z
    ww = med_depth * cam_data.sensor_width / cam_data.lens
    wh = ww * 1080.0 / 1920.0
    med_x_px = (cam_space.x / (ww * 0.5) * 0.5 + 0.5) * 1920.0
    med_y_px = (0.5 - cam_space.y / (wh * 0.5) * 0.5) * 1080.0
    med_diam_px = (2 * 0.0294 * 0.90 / ww) * 960.0
    start_scale = med_diam_px / 1920.0 * world_width
    start_x = ((med_x_px / 1920.0) * 2.0 - 1.0) * world_width * 0.5
    start_y = (1.0 - (med_y_px / 1080.0) * 2.0) * world_height * 0.5
    print(f"CROSS_SCREEN t={CROSS_T} px=({med_x_px:.1f},{med_y_px:.1f}) diam={med_diam_px:.1f} scale={start_scale:.5f}")

    def key_ui_logo(t, x, y, size, rot_deg):
        f = frame_at(t)
        ui_logo.location = (x, y, -depth)
        ui_logo.rotation_euler = (0.0, 0.0, math.radians(rot_deg))
        ui_logo.scale = (size, size, 1.0)
        ui_logo.keyframe_insert("location", frame=f)
        ui_logo.keyframe_insert("rotation_euler", frame=f)
        ui_logo.keyframe_insert("scale", frame=f)

    # Fondu/morphose douce médaillon -> tuile au même endroit (≈0,7 s).
    key_ui_logo(0.0, final_x, final_y, 0.0001, 30.0)
    key_ui_logo(7.02, start_x, start_y, 0.0001, 28.0)
    key_ui_logo(7.15, start_x, start_y, start_scale * 0.02, 26.0)
    key_ui_logo(7.40, start_x, start_y, start_scale * 0.20, 18.0)
    key_ui_logo(7.60, start_x, start_y, start_scale * 0.48, 10.0)
    key_ui_logo(7.78, start_x, start_y, start_scale * 0.78, 4.0)
    key_ui_logo(7.88, start_x, start_y, start_scale * 0.97, 2.0)

    # Vol fluide (courbe de Bézier en pixels, échantillonnée toutes les 2 images).
    p0 = Vector((med_x_px, med_y_px))
    p1 = Vector((med_x_px - 250.0, med_y_px - 165.0))
    p2 = Vector((430.0, 105.0))
    p3 = Vector((UI_TARGET_X, UI_TARGET_Y))
    flight_start = 7.88
    flight_end = 9.28
    steps = int((flight_end - flight_start) * FPS / 2) + 1
    for i in range(steps + 1):
        u = i / steps
        e = smoothstep(u)
        pos = (
            (1 - e) ** 3 * p0
            + 3 * (1 - e) ** 2 * e * p1
            + 3 * (1 - e) * e**2 * p2
            + e**3 * p3
        )
        t = flight_start + (flight_end - flight_start) * u
        # taille : interpolation douce avec très léger dépassement de pose.
        base_size = start_scale + (final_size - start_scale) * smoothstep(u)
        if 0.86 <= u <= 1.0:
            extra = math.sin((u - 0.86) / 0.14 * math.pi) * 0.035
            size = base_size * (1.0 + extra)
        else:
            size = base_size
        rot = 4.0 * (1.0 - smoothstep(min(1.0, u * 2.2)))
        px = pos.x
        py = pos.y
        # Convertit les pixels en coordonnées caméra locales.
        x_local = ((px / 1920.0) * 2.0 - 1.0) * world_width * 0.5
        y_local = (1.0 - (py / 1080.0) * 2.0) * world_height * 0.5
        key_ui_logo(t, x_local, y_local, size, rot)
    key_ui_logo(9.42, final_x, final_y, final_size, 0.0)
    key_ui_logo(10.0, final_x, final_y, final_size, 0.0)

    # ------------------------------ Fades ------------------------------
    start_fade, start_alpha = make_fade_plane("StartFade", "#03070e", depth=0.06, cam=cam)
    animate_alpha(start_alpha, [(0.0, 1.0), (0.15, 0.92), (0.85, 0.0), (10.0, 0.0)])
    end_fade, end_alpha = make_fade_plane("EndFade", UI_BG_HEX, depth=0.18, cam=cam)
    animate_alpha(end_alpha, [(0.0, 0.0), (7.7, 0.0), (8.55, 0.72), (9.15, 1.0), (10.0, 1.0)])

    scene.frame_set(1)
    if args.mode == "preview":
        frames = [int(x) for x in args.frames.split(",") if x.strip()] or [
            frame_at(t)
            for t in (0.6, 1.5, 2.6, 3.8, 4.7, 5.16, 5.35, 5.75, 6.2, 6.85, 7.15, 7.35, 7.6, 7.95, 8.35, 8.8, 9.3, 9.95)
        ]
        for f in frames:
            scene.frame_set(f)
            scene.render.filepath = str(out_dir / f"preview_{f:04d}.png")
            bpy.ops.render.render(write_still=True)
            print("PREVIEW", f, scene.render.filepath)
    else:
        scene.render.filepath = str(out_dir / "frame_")
        bpy.ops.render.render(animation=True)
        print("RENDER_DONE", out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
