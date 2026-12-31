"""Fichiers de fabrication : Gerber RS-274X (X2), percages Excellon, zip pour le fabricant, et serigraphie."""
import os
import sys
import zipfile
from functools import reduce
from matplotlib.textpath import TextPath
from matplotlib.font_manager import FontProperties
from shapely.geometry import Point, LineString, Polygon, box
from shapely.ops import unary_union
from shapely import affinity
import carte as C
import geo

OUT = sys.argv[1] if len(sys.argv) > 1 else "out"
GDIR = os.path.join(OUT, "fabrication")
POLICE = FontProperties(family="DejaVu Sans", weight="bold")


# ---------------- serigraphie ----------------
def texte(s, x, y, h, rot=0, ancre="c"):
    """polygones du texte s, hauteur de capitale h (mm), centre (ou debut) en (x, y), rot en degres (sens trigo vu de dessus)"""
    tp = TextPath((0, 0), s, size=h / 0.73, prop=POLICE)
    polys = [Polygon(p) for p in tp.to_polygons() if len(p) >= 3]
    polys = [p.buffer(0) for p in polys if p.area > 1e-6]
    if not polys:
        return Polygon()
    polys.sort(key=lambda p: -p.area)
    g = reduce(lambda a, b: a.symmetric_difference(b), polys)
    g = affinity.scale(g, 1, -1, origin=(0, 0))       # y vers le bas
    x0, y0, x1, y1 = g.bounds
    dx = -(x0 + x1) / 2 if ancre == "c" else -x0
    g = affinity.translate(g, dx, -(y0 + y1) / 2)
    g = affinity.rotate(g, -rot, origin=(0, 0))
    return affinity.translate(g, x, y)


def serigraphie():
    t = 0.15
    g = []

    def rect(x0, y0, x1, y1):
        g.append(box(x0, y0, x1, y1).exterior.buffer(t / 2, 8))

    for c in C.COMPOSANTS:
        ref = c["ref"]
        if "centre" in c:
            cx, cy = c["centre"]
            g.append(Point(cx, cy).buffer(c["diam"] / 2, 48).exterior.buffer(t / 2, 8))
        elif ref == "U1":
            for xa, xb in ((C.XL, C.XL), (C.XR2, C.XR)):   # barrettes femelles (2 rangees possibles a droite)
                rect(xa - 1.27, C.Y0 - 1.27, xb + 1.27, C.Y0 + 14 * C.P + 1.27)
            g.append(texte("22,9", C.XR2, 7.2, 0.8, 90))
            g.append(texte("25,4", C.XR, 7.2, 0.8, 90))
        else:
            rect(*c["corps"])
    # contour du module ESP32 (en pointilles) et zone d'antenne
    x0, y0, x1, y1 = 15.85, 0.9, 44.15, 49.0
    perim = [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]
    for (ax, ay), (bx, by) in perim:
        L = LineString([(ax, ay), (bx, by)])
        n = int(L.length / 1.6)
        for i in range(n):
            if i % 2 == 0:
                seg = LineString([L.interpolate(i * 1.6), L.interpolate(min((i + 1) * 1.6, L.length))])
                g.append(seg.buffer(t / 2, 8))
    g.append(texte("ANTENNE", 30, 3.2, 1.0))
    g.append(texte("ESP32 DevKit V1", 30, 30.0, 1.3))
    g.append(texte("USB", 30, 47.2, 1.0))
    # reperes et marques de broche 1
    pos_ref = {"U1": (30, 8.0), "R1": (52.9, 41.8, 90), "R2": (29.0, 65.8, 90), "R3": (10.0, 33.8), "R4": (8.8, 40.0),
               "R5": (10.3, 45.3, 90), "C1": (2.3, 42.3, 90), "C2": (43.4, 52.4), "D1": (4.6, 70.3),
               "BZ1": (6.6, 56.8), "J1": (21.55, 63.0), "J6": (13.85, 63.0), "J2": (34.8, 70.3), "J3": (47.15, 70.3),
               "J4": (13.0, 70.3), "J5": (23.7, 70.3)}
    for c in C.COMPOSANTS:
        p = pos_ref[c["ref"]]
        g.append(texte(c["ref"], p[0], p[1], 1.0, p[2] if len(p) > 2 else 0))
        if c["genre"] == "jst":
            _, x, y, *_ = c["pads"][0]
            g.append(Point(x, y - 2.9).buffer(0.35, 16))
            for (num, px, py, *_), nom in zip(c["pads"], c["noms"]):
                g.append(texte(nom, px, py + 2.3, 0.55))
    g.append(texte("+", 45.9, 53.3, 1.0))                 # polarite C2
    g.append(texte("K", 3.4, 66.0, 0.9))                  # cathode LED
    g.append(texte("STATION METEO", 55.2, 26.0, 1.5, 90))
    g.append(texte("ISMAGI - CI3 IA", 57.5, 26.0, 1.0, 90))
    g.append(texte("Aya & Kaoutar  v2  2026", 55.2, 60.0, 1.0, 90))
    sil = unary_union(g)
    # pas d'encre sur les pastilles
    ouv = [geo.pad_geo(x, y, f, d + 0.1).buffer(0.15) for c in C.COMPOSANTS for (_, x, y, f, d, _, _) in c["pads"]]
    ouv += [Point(x, y).buffer(C.D_TROU / 2 + 0.3) for x, y in C.TROUS]
    sil = sil.difference(unary_union(ouv)).intersection(geo.carte_contour().buffer(-0.2))
    return sil


# ---------------- ecriture Gerber ----------------
def fmt(v):
    return str(int(round(v * 1e6)))


def xy(x, y):
    return f"X{fmt(x)}Y{fmt(C.H - y)}"


class Gerber:
    def __init__(self, fonction, polarite="Positive"):
        self.l = ["%TF.GenerationSoftware,ISMAGI,station-meteo-pcbgen,1.0*%",
                  f"%TF.FileFunction,{fonction}*%", f"%TF.FilePolarity,{polarite}*%",
                  "%FSLAX46Y46*%", "%MOMM*%", "%LPD*%", "G01*"]
        self.ap = {}
        self.corps = []

    def aperture(self, forme, d):
        k = (forme, round(d, 4))
        if k not in self.ap:
            code = 10 + len(self.ap)
            self.ap[k] = code
            self.l.append(f"%ADD{code}C,{d:.4f}*%" if forme == "circle" else f"%ADD{code}R,{d:.4f}X{d:.4f}*%")
        return self.ap[k]

    def flash(self, x, y, forme, d):
        self.corps += [f"D{self.aperture(forme, d)}*", f"{xy(x, y)}D03*"]

    def trace(self, pts, w):
        self.corps.append(f"D{self.aperture('circle', w)}*")
        self.corps.append(f"{xy(*pts[0])}D02*")
        self.corps += [f"{xy(*p)}D01*" for p in pts[1:]]

    def anneau(self, coords):
        c = list(coords)
        self.corps += ["G36*", f"{xy(*c[0])}D02*"] + [f"{xy(*p)}D01*" for p in c[1:]] + ["G37*"]

    def region(self, geom):
        """polygones (avec trous) en regions G36/G37 : du plus grand au plus petit, trous en polarite claire"""
        polys = [geom] if geom.geom_type == "Polygon" else list(getattr(geom, "geoms", []))
        polys = [p for p in polys if p.geom_type == "Polygon" and not p.is_empty]
        for p in sorted(polys, key=lambda p: -p.area):
            self.anneau(p.exterior.coords)
            if p.interiors:
                self.corps.append("%LPC*%")
                for i in p.interiors:
                    self.anneau(i.coords)
                self.corps.append("%LPD*%")

    def ecrire(self, nom):
        with open(os.path.join(GDIR, nom), "w", newline="\n") as f:
            f.write("\n".join(self.l + self.corps + ["M02*"]) + "\n")


def pads_tous():
    for c in C.COMPOSANTS:
        for num, x, y, forme, d, perc, net in c["pads"]:
            yield c, num, x, y, forme, d, perc, net


def generer():
    os.makedirs(GDIR, exist_ok=True)
    obj = geo.objets()
    err, plan = geo.drc(verbose=True)
    if err:
        sys.exit("DRC en echec : fichiers non generes")
    base = "station_meteo"
    # cuivre dessus
    g = Gerber("Copper,L1,Top")
    for couche, net, w, pts in C.PISTES:
        if couche == "F.Cu":
            g.trace(pts, w)
    for _, _, x, y, f, d, _, _ in pads_tous():
        g.flash(x, y, f, d)
    for x, y, d, _, _ in C.VIAS:
        g.flash(x, y, "circle", d)
    g.ecrire(f"{base}-F_Cu.gtl")
    # cuivre dessous : plan de masse + pastilles + pistes
    g = Gerber("Copper,L2,Bot")
    g.region(plan)
    for _, _, x, y, f, d, _, _ in pads_tous():
        g.flash(x, y, f, d)
    for x, y, d, _, _ in C.VIAS:
        g.flash(x, y, "circle", d)
    for couche, net, w, pts in C.PISTES:
        if couche == "B.Cu":
            g.trace(pts, w)
    g.ecrire(f"{base}-B_Cu.gbl")
    # vernis epargne (ouvertures sur les pastilles, vias couverts)
    for cote, ext, fn in (("Top", "gts", "F_Mask"), ("Bot", "gbs", "B_Mask")):
        g = Gerber(f"Soldermask,{cote}", "Negative")
        for _, _, x, y, f, d, _, _ in pads_tous():
            g.flash(x, y, f, d + 0.1)
        for x, y in C.TROUS:
            g.flash(x, y, "circle", C.D_TROU + 0.2)
        g.ecrire(f"{base}-{fn}.{ext}")
    # serigraphie dessus
    sil = serigraphie()
    g = Gerber("Legend,Top")
    g.region(sil)
    g.ecrire(f"{base}-F_Silkscreen.gto")
    # contour
    g = Gerber("Profile,NP")
    g.trace(list(geo.carte_contour().exterior.coords), 0.1)
    g.ecrire(f"{base}-Edge_Cuts.gm1")
    # percages
    pth = {}
    for _, _, x, y, f, d, perc, _ in pads_tous():
        pth.setdefault(perc, []).append((x, y))
    for x, y, d, perc, _ in C.VIAS:
        pth.setdefault(perc, []).append((x, y))
    for nom, trous, plat in ((f"{base}-PTH.drl", pth, "PTH"), (f"{base}-NPTH.drl", {C.D_TROU: C.TROUS}, "NPTH")):
        l = ["M48", f"; DRILL file station-meteo ; {plat}", f";TF.FileFunction,{'Plated' if plat == 'PTH' else 'NonPlated'},1,2,{plat}",
             "FMAT,2", "METRIC"]
        outils = sorted(trous)
        for i, d in enumerate(outils, 1):
            l.append(f"T{i}C{d:.3f}")
        l += ["%", "G90", "G05"]
        for i, d in enumerate(outils, 1):
            l.append(f"T{i}")
            l += [f"X{x:.3f}Y{C.H - y:.3f}" for x, y in trous[d]]
        l.append("M30")
        open(os.path.join(GDIR, nom), "w", newline="\n").write("\n".join(l) + "\n")
    # zip pour le fabricant
    z = os.path.join(GDIR, "station_meteo_gerbers.zip")
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(x for x in os.listdir(GDIR) if not x.endswith(".zip")):
            info = zipfile.ZipInfo(f, (2026, 12, 31, 0, 0, 0))      # date fixe : zip identique a chaque generation
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, open(os.path.join(GDIR, f), "rb").read())
    print("fichiers :", sorted(os.listdir(GDIR)))
    print("zip :", z, os.path.getsize(z), "octets")
    import verifier_gerbers
    if verifier_gerbers.verifier(GDIR):
        sys.exit("Les Gerber ecrits ne correspondent pas a la carte : NE PAS COMMANDER")
    print("percages :", {k: len(v) for k, v in pth.items()}, "+", len(C.TROUS), "trous de fixation")
    return plan, sil


if __name__ == "__main__":
    generer()
