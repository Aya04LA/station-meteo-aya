"""Ecrit station_meteo.kicad_pcb (format KiCad 8) et un .kicad_pro avec les regles de conception."""
import itertools
import json
import math
import os
import sys
import uuid
import carte as C

OUT = sys.argv[1] if len(sys.argv) > 1 else "out"
KDIR = os.path.join(OUT, "kicad")
os.makedirs(KDIR, exist_ok=True)

LIB = {
    "U1": "station_meteo:ESP32_DevKit_V1_30p_P2.54mm_Row25.4mm",
    "J1": "Connector_JST:JST_XH_B2B-XH-A_1x02_P2.50mm_Vertical",
    "J5": "Connector_JST:JST_XH_B2B-XH-A_1x02_P2.50mm_Vertical",
    "J6": "Connector_JST:JST_XH_B2B-XH-A_1x02_P2.50mm_Vertical",
    "J3": "Connector_JST:JST_XH_B3B-XH-A_1x03_P2.50mm_Vertical",
    "J2": "Connector_JST:JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical",
    "J4": "Connector_JST:JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical",
    "R3": "Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal",
    "C1": "Capacitor_THT:C_Disc_D3.0mm_W2.0mm_P2.50mm",
    "C2": "Capacitor_THT:CP_Radial_D5.0mm_P2.50mm",
    "D1": "LED_THT:LED_D5.0mm",
    "BZ1": "Buzzer_Beeper:Buzzer_12x9.5RM7.6",
}
for r in ("R1", "R2", "R4", "R5"):
    LIB[r] = "Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal"


_compteur = itertools.count()


def u():
    """identifiants stables : relancer le script sans rien changer redonne le meme fichier"""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"station-meteo-aya/pcb/{next(_compteur)}"))


def q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def n(v):
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


NETS = [""] + sorted({p[6] for c in C.COMPOSANTS for p in c["pads"] if p[6]})
NID = {name: i for i, name in enumerate(NETS)}


def angle_fp(c):
    """orientation KiCad pour retrouver l'empreinte de bibliotheque (pastille 2 a +x en local)"""
    p = c["pads"]
    if len(p) < 2 or c["ref"] == "U1":
        return 0
    dx, dy = p[1][1] - p[0][1], p[1][2] - p[0][2]
    if abs(dy) < 1e-6:
        return 0 if dx > 0 else 180
    return 270 if dy > 0 else 90


def local(dx, dy, th):
    """coordonnees carte (relatives a l'origine de l'empreinte) -> coordonnees locales, rotation KiCad th (trigo a l'ecran)"""
    t = math.radians(th)
    return dx * math.cos(t) - dy * math.sin(t), dx * math.sin(t) + dy * math.cos(t)


def effets(h=1.0, e=0.15):
    return f"(effects (font (size {n(h)} {n(h)}) (thickness {n(e)})))"


def empreinte(c):
    ox, oy = c["pads"][0][1], c["pads"][0][2]
    th = angle_fp(c)
    L = [f'\t(footprint {q(LIB[c["ref"]])} (layer "F.Cu") (uuid {q(u())}) (at {n(ox)} {n(oy)} {th})']
    x0, y0, x1, y1 = c["corps"]
    rx, ry = local((x0 + x1) / 2 - ox, y0 - 1.2 - oy, th)
    L.append(f'\t\t(property "Reference" {q(c["ref"])} (at {n(rx)} {n(ry)} {th}) (layer "F.SilkS") (uuid {q(u())}) {effets()})')
    vx, vy = local((x0 + x1) / 2 - ox, (y0 + y1) / 2 - oy, th)
    L.append(f'\t\t(property "Value" {q(c["valeur"])} (at {n(vx)} {n(vy)} {th}) (layer "F.Fab") (uuid {q(u())}) {effets(0.8, 0.12)})')
    L.append("\t\t(attr through_hole)")
    if "centre" in c:
        cx, cy = local(c["centre"][0] - ox, c["centre"][1] - oy, th)
        L.append(f'\t\t(fp_circle (center {n(cx)} {n(cy)}) (end {n(cx + c["diam"] / 2)} {n(cy)}) '
                 f'(stroke (width 0.12) (type solid)) (fill none) (layer "F.SilkS") (uuid {q(u())}))')
    else:
        a = local(x0 - ox, y0 - oy, th)
        b = local(x1 - ox, y1 - oy, th)
        L.append(f'\t\t(fp_rect (start {n(a[0])} {n(a[1])}) (end {n(b[0])} {n(b[1])}) '
                 f'(stroke (width 0.12) (type solid)) (fill none) (layer "F.SilkS") (uuid {q(u())}))')
    a = local(x0 - 0.15 - ox, y0 - 0.15 - oy, th)
    b = local(x1 + 0.15 - ox, y1 + 0.15 - oy, th)
    L.append(f'\t\t(fp_rect (start {n(a[0])} {n(a[1])}) (end {n(b[0])} {n(b[1])}) '
             f'(stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd") (uuid {q(u())}))')
    for num, x, y, forme, d, perc, net in c["pads"]:
        lx, ly = local(x - ox, y - oy, th)
        nets = f' (net {NID[net]} {q(net)})' if net else ""
        L.append(f'\t\t(pad {q(num)} thru_hole {forme} (at {n(lx)} {n(ly)} {th}) (size {n(d)} {n(d)}) (drill {n(perc)}) '
                 f'(layers "*.Cu" "*.Mask") (remove_unused_layers no){nets} (uuid {q(u())}))')
    L.append("\t)")
    return L


def trou(i, x, y):
    return [f'\t(footprint "MountingHole:MountingHole_3.2mm_M3" (layer "F.Cu") (uuid {q(u())}) (at {n(x)} {n(y)})',
            f'\t\t(property "Reference" "H{i}" (at 0 -3.8 0) (layer "F.Fab") (uuid {q(u())}) {effets(0.8, 0.12)})',
            f'\t\t(property "Value" "M3" (at 0 3.8 0) (layer "F.Fab") (uuid {q(u())}) {effets(0.8, 0.12)})',
            "\t\t(attr exclude_from_pos_files exclude_from_bom)",
            f'\t\t(fp_circle (center 0 0) (end 2.75 0) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd") (uuid {q(u())}))',
            f'\t\t(pad "" np_thru_hole circle (at 0 0) (size 3.2 3.2) (drill 3.2) (layers "*.Cu" "*.Mask") (uuid {q(u())}))',
            "\t)"]


def poly(pts):
    return "(polygon (pts " + " ".join(f"(xy {n(x)} {n(y)})" for x, y in pts) + "))"


def cercle(x, y, r, k=24):
    return [(x + r * math.cos(2 * math.pi * i / k), y + r * math.sin(2 * math.pi * i / k)) for i in range(k)]


def interdit(pts, nom):
    return [f'\t(zone (net 0) (net_name "") (layers "F.Cu" "B.Cu") (uuid {q(u())}) (name {q(nom)}) (hatch edge 0.5)',
            "\t\t(connect_pads (clearance 0)) (min_thickness 0.25) (filled_areas_thickness no)",
            "\t\t(keepout (tracks not_allowed) (vias not_allowed) (pads allowed) (copperpour not_allowed) (footprints allowed))",
            "\t\t(fill (thermal_gap 0.5) (thermal_bridge_width 0.5))", f"\t\t{poly(pts)}", "\t)"]


def generer():
    L = ['(kicad_pcb (version 20240108) (generator "station_meteo_pcbgen") (generator_version "8.0")',
         "\t(general (thickness 1.6) (legacy_teardrops no))", '\t(paper "A4")',
         '\t(title_block (title "Station meteo ISMAGI - carte ESP32") (date "2026-12-31") (rev "2") '
         '(company "ISMAGI CI3 IA") (comment 1 "Aya & Kaoutar - Sujet 15"))',
         "\t(layers", '\t\t(0 "F.Cu" signal)', '\t\t(31 "B.Cu" signal)', '\t\t(32 "B.Adhes" user "B.Adhesive")',
         '\t\t(33 "F.Adhes" user "F.Adhesive")', '\t\t(34 "B.Paste" user)', '\t\t(35 "F.Paste" user)',
         '\t\t(36 "B.SilkS" user "B.Silkscreen")', '\t\t(37 "F.SilkS" user "F.Silkscreen")', '\t\t(38 "B.Mask" user)',
         '\t\t(39 "F.Mask" user)', '\t\t(40 "Dwgs.User" user "User.Drawings")', '\t\t(41 "Cmts.User" user "User.Comments")',
         '\t\t(44 "Edge.Cuts" user)', '\t\t(45 "Margin" user)', '\t\t(46 "B.CrtYd" user "B.Courtyard")',
         '\t\t(47 "F.CrtYd" user "F.Courtyard")', '\t\t(48 "B.Fab" user)', '\t\t(49 "F.Fab" user)', "\t)",
         "\t(setup (pad_to_mask_clearance 0.05) (allow_soldermask_bridges_in_footprints no))"]
    L += [f"\t(net {i} {q(name)})" for i, name in enumerate(NETS)]
    for c in C.COMPOSANTS:
        L += empreinte(c)
    for i, (x, y) in enumerate(C.TROUS, 1):
        L += trou(i, x, y)
    # contour : 4 droites + 4 arcs R3
    W, H, r = C.W, C.H, 3.0
    s = math.sqrt(0.5)
    segs = [((r, 0), (W - r, 0)), ((W, r), (W, H - r)), ((W - r, H), (r, H)), ((0, H - r), (0, r))]
    for a, b in segs:
        L.append(f'\t(gr_line (start {n(a[0])} {n(a[1])}) (end {n(b[0])} {n(b[1])}) (stroke (width 0.1) (type default)) '
                 f'(layer "Edge.Cuts") (uuid {q(u())}))')
    for (cx, cy), (sx, sy), (ex, ey), (mx, my) in [
            ((r, r), (0, r), (r, 0), (-s, -s)), ((W - r, r), (W - r, 0), (W, r), (s, -s)),
            ((W - r, H - r), (W, H - r), (W - r, H), (s, s)), ((r, H - r), (r, H), (0, H - r), (-s, s))]:
        L.append(f'\t(gr_arc (start {n(sx)} {n(sy)}) (mid {n(cx + mx * r)} {n(cy + my * r)}) (end {n(ex)} {n(ey)}) '
                 f'(stroke (width 0.1) (type default)) (layer "Edge.Cuts") (uuid {q(u())}))')
    # textes de serigraphie de la carte
    for t, x, y, h, rot in [("STATION METEO", 55.2, 26.0, 1.5, 90), ("ISMAGI - CI3 IA", 57.5, 26.0, 1.0, 90),
                            ("Aya & Kaoutar  v2  2026", 55.2, 60.0, 1.0, 90)]:
        L.append(f'\t(gr_text {q(t)} (at {n(x)} {n(y)} {rot}) (layer "F.SilkS") (uuid {q(u())}) '
                 f'(effects (font (size {n(h)} {n(h)}) (thickness {n(h * 0.16)}) bold)))')
    # pistes et vias
    for couche, net, w, pts in C.PISTES:
        for a, b in zip(pts, pts[1:]):
            L.append(f'\t(segment (start {n(a[0])} {n(a[1])}) (end {n(b[0])} {n(b[1])}) (width {n(w)}) '
                     f'(layer {q(couche)}) (net {NID[net]}) (uuid {q(u())}))')
    for x, y, d, perc, net in C.VIAS:
        L.append(f'\t(via (at {n(x)} {n(y)}) (size {n(d)}) (drill {n(perc)}) (layers "F.Cu" "B.Cu") (net {NID[net]}) (uuid {q(u())}))')
    # plan de masse en face arriere (KiCad le remplit avec la touche B)
    e = C.EDGE
    L += [f'\t(zone (net {NID["GND"]}) (net_name "GND") (layer "B.Cu") (uuid {q(u())}) (name "plan GND") (hatch edge 0.5)',
          f"\t\t(connect_pads (clearance {n(C.CLEAR)})) (min_thickness 0.25) (filled_areas_thickness no)",
          "\t\t(fill yes (thermal_gap 0.4) (thermal_bridge_width 0.5) (island_removal_mode 0))",
          f"\t\t{poly([(e, e), (C.W - e, e), (C.W - e, C.H - e), (e, C.H - e)])}", "\t)"]
    for i, (x, y) in enumerate(C.TROUS, 1):
        L += interdit(cercle(x, y, C.R_TETE), f"tete de vis H{i}")
    x0, y0, x1, y1 = C.ANTENNE
    L += interdit([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], "antenne ESP32")
    L.append(")")
    texte = "\n".join(L) + "\n"
    # controle : parentheses equilibrees hors chaines
    prof, dans, esc = 0, False, False
    for ch in texte:
        if dans:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                dans = False
        elif ch == '"':
            dans = True
        elif ch == "(":
            prof += 1
        elif ch == ")":
            prof -= 1
            assert prof >= 0
    assert prof == 0 and not dans, "s-expression mal formee"
    open(os.path.join(KDIR, "station_meteo.kicad_pcb"), "w", newline="\n", encoding="utf8").write(texte)
    pro = {"meta": {"filename": "station_meteo.kicad_pro", "version": 1},
           "board": {"design_settings": {"rules": {"min_clearance": 0.3, "min_track_width": 0.3, "min_via_diameter": 0.8,
                                                   "min_through_hole_diameter": 0.3, "min_copper_edge_clearance": 0.5,
                                                   "min_hole_clearance": 0.25}}},
           "net_settings": {"classes": [{"name": "Default", "clearance": 0.3, "track_width": 0.4, "via_diameter": 0.9,
                                         "via_drill": 0.4, "wire_width": 6, "bus_width": 12, "line_style": 0,
                                         "schematic_color": "rgba(0, 0, 0, 0.000)", "pcb_color": "rgba(0, 0, 0, 0.000)",
                                         "diff_pair_gap": 0.25, "diff_pair_via_gap": 0.25, "diff_pair_width": 0.2,
                                         "microvia_diameter": 0.3, "microvia_drill": 0.1, "priority": 2147483647}],
                            "meta": {"version": 3}}}
    json.dump(pro, open(os.path.join(KDIR, "station_meteo.kicad_pro"), "w", newline="\n"), indent=2)
    print("kicad_pcb :", len(L), "lignes,", len(NETS) - 1, "nets,", len(C.COMPOSANTS), "composants,",
          sum(len(p[3]) - 1 for p in C.PISTES), "segments,", len(C.VIAS), "via(s)")


if __name__ == "__main__":
    generer()
