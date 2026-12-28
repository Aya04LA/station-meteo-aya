"""Images du PCB route : faces avant/arriere (2D) et carte equipee (3D)."""
import os
import sys
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import PathPatch
from matplotlib.path import Path
import manifold3d as mf
import shapely
from shapely.geometry import Point, box
from shapely.ops import unary_union
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from raster import rendre
import carte as C
import geo
import fab

OUT = sys.argv[1] if len(sys.argv) > 1 else "out"
rgb = lambda h: np.array(matplotlib.colors.to_rgb(h))
VERT, VERT_CU, OR, BLANC = "#16603a", "#2c8a52", "#d8b04a", "#f4f4f0"

obj = geo.objets()
_, plan = geo.drc(verbose=False)
sil = fab.serigraphie()
cu = {k: unary_union([g for c, n, g, _ in obj if c == k]) for k in ("F.Cu", "B.Cu")}
cu["B.Cu"] = unary_union([cu["B.Cu"], plan])
pads = unary_union([geo.pad_geo(x, y, f, d) for c in C.COMPOSANTS for (_, x, y, f, d, _, _) in c["pads"]]
                   + [Point(x, y).buffer(d / 2, 24) for x, y, d, _, _ in C.VIAS])
percages = unary_union([Point(x, y).buffer(p / 2, 16) for c in C.COMPOSANTS for (_, x, y, _, _, p, _) in c["pads"]]
                       + [Point(x, y).buffer(p / 2, 16) for x, y, _, p, _ in C.VIAS]
                       + [Point(x, y).buffer(C.D_TROU / 2, 32) for x, y in C.TROUS])
contour = geo.carte_contour()


def chemin(g):
    polys = [g] if g.geom_type == "Polygon" else [p for p in getattr(g, "geoms", []) if p.geom_type == "Polygon"]
    verts, codes = [], []
    for p in polys:
        for ring in [p.exterior] + list(p.interiors):
            c = np.asarray(ring.coords)
            verts += c.tolist()
            codes += [Path.MOVETO] + [Path.LINETO] * (len(c) - 2) + [Path.CLOSEPOLY]
    return Path(verts, codes) if verts else None


def dessiner(ax, g, couleur, miroir=False, z=1, alpha=1):
    if g.is_empty:
        return
    if miroir:
        g = shapely.affinity.scale(g, -1, 1, origin=(C.W / 2, 0))
    p = chemin(g)
    if p is not None:
        ax.add_patch(PathPatch(p, facecolor=couleur, edgecolor="none", zorder=z, alpha=alpha))


def faces():
    fig, axs = plt.subplots(1, 2, figsize=(15, 10.6))
    for ax, (titre, couche, miroir) in zip(axs, [("Face avant (composants)", "F.Cu", False),
                                                  ("Face arrière (plan de masse GND, vue miroir)", "B.Cu", True)]):
        dessiner(ax, contour, VERT, miroir, 1)
        dessiner(ax, cu[couche], VERT_CU, miroir, 2)
        dessiner(ax, pads, OR, miroir, 3)
        if couche == "F.Cu":
            dessiner(ax, sil, BLANC, miroir, 4)
        dessiner(ax, percages, "#202020", miroir, 5)
        ax.set_xlim(-1, C.W + 1)
        ax.set_ylim(C.H + 1, -1)
        ax.set_aspect("equal")
        ax.set_axis_off()
        ax.set_title(titre, fontsize=14)
    fig.suptitle("PCB routé 60 × 80 mm, 2 couches : pistes en face avant, plan GND au dos", fontsize=17, fontweight="bold", y=0.99)
    plt.tight_layout(rect=[0, 0, 1, 0.95])
    fig.savefig(os.path.join(OUT, "pcb_route_faces.png"), dpi=110, facecolor="white")


# ---------------- 3D ----------------
T = 1.6


def F(y):
    return C.H - y


def boite(x0, y0, z0, x1, y1, z1):
    return mf.Manifold.cube((x1 - x0, y1 - y0, z1 - z0)).translate((x0, y0, z0))


def cyl(x, y, z0, h, r, n=32):
    return mf.Manifold.cylinder(h, r, r, n).translate((x, y, z0))


def tris(m):
    me = m.to_mesh()
    v = np.asarray(me.vert_properties)[:, :3]
    return v[np.asarray(me.tri_verts)]


def plat(g, z, haut=True):
    """triangles d'une surface plane (polygones shapely) a la cote z, en coordonnees 3D (y retourne)"""
    if g.is_empty:
        return np.zeros((0, 3, 3))
    tri = shapely.constrained_delaunay_triangles(g)
    out = []
    for t in tri.geoms:
        c = np.asarray(t.exterior.coords)[:3]
        if not g.buffer(1e-6).contains(t.representative_point()):
            continue
        out.append([(x, F(y), z) for x, y in c])
    return np.asarray(out, dtype=float).reshape(-1, 3, 3)


def scene():
    o = []
    carte = boite(0, 0, 0, C.W, C.H, T)
    coins = [(3, 3), (C.W - 3, 3), (3, C.H - 3), (C.W - 3, C.H - 3)]
    for (cx, cy), (sx, sy) in zip(coins, [(-1, -1), (1, -1), (-1, 1), (1, 1)]):
        coin = boite(cx if sx > 0 else -1, F(cy) if sy < 0 else -1, -1, C.W + 1 if sx > 0 else cx, C.H + 1 if sy < 0 else F(cy), T + 1)
        carte = carte - (coin - cyl(cx, F(cy), -2, T + 4, 3, 48))
    for c in C.COMPOSANTS:
        for (_, x, y, _, _, p, _) in c["pads"]:
            carte = carte - cyl(x, F(y), -1, T + 2, p / 2, 12)
    for x, y in C.TROUS:
        carte = carte - cyl(x, F(y), -1, T + 2, C.D_TROU / 2)
    tc = [(tris(carte), rgb(VERT))]
    # surface : cuivre sous vernis, pastilles, serigraphie
    tc.append((plat(cu["F.Cu"].difference(pads).intersection(contour.buffer(-0.01)), T + 0.02), rgb(VERT_CU)))
    tc.append((plat(pads.difference(percages), T + 0.04), rgb(OR)))
    tc.append((plat(sil.difference(pads.buffer(0.05)), T + 0.05), rgb(BLANC)))
    # composants
    objets = []
    for xh in (C.XL, C.XR):
        objets.append((boite(xh - 1.27, F(C.Y0 + 14 * C.P) - 1.27, T, xh + 1.27, F(C.Y0) + 1.27, T + 8.5), "#262626"))
    zb = T + 8.5 + 2.5
    objets.append((boite(15.85, F(49), T + 8.5 + 1.0, 44.15, F(-5), zb), "#1e293b"))
    objets.append((boite(21.5, F(21.5), zb, 38.5, F(3.5), zb + 3.2), "#d1d5db"))
    objets.append((boite(20.5, F(2.0), zb, 39.5, F(-4.0), zb + 0.8), "#0f172a"))
    objets.append((boite(26, F(49.5), zb, 34, F(45.5), zb + 3), "#9ca3af"))
    for xh in (C.XL, C.XR):        # broches males de l'ESP32 dans les barrettes
        objets.append((boite(xh - 1.27, F(C.Y0 + 14 * C.P) - 1.27, T + 8.5, xh + 1.27, F(C.Y0) + 1.27, T + 9.5), "#111"))
    bagues = {"R1": "#e7d3a8", "R2": "#e7d3a8", "R3": "#8fb3d9", "R4": "#8fb3d9", "R5": "#e7d3a8"}
    for c in C.COMPOSANTS:
        ref, (x0, y0, x1, y1) = c["ref"], c["corps"]
        if c["genre"] == "axial":
            (_, ax_, ay, *_), (_, bx, by, *_) = c["pads"]
            if ax_ == bx:
                objets.append((cyl(ax_, F(y1), T + 1.25, 0, 0) if False else
                               mf.Manifold.cylinder(y1 - y0, 1.25, 1.25, 24).rotate((90, 0, 0)).translate((ax_, F(y0), T + 1.35)),
                               bagues[ref]))
            else:
                objets.append((mf.Manifold.cylinder(x1 - x0, 1.25, 1.25, 24).rotate((0, 90, 0)).translate((x0, F(ay), T + 1.35)),
                               bagues[ref]))
        elif ref == "C1":
            objets.append((boite(x0 + 0.5, F(y1) + 0.4, T + 1.0, x1 - 0.5, F(y0) - 0.4, T + 5.0), "#f59e0b"))
        elif ref == "C2":
            cx, cy = c["centre"]
            objets.append((cyl(cx, F(cy), T, 11, 2.5), "#1e3a8a"))
            objets.append((cyl(cx, F(cy), T + 11, 0.05, 2.2), "#cbd5e1"))
        elif ref == "D1":
            cx, cy = c["centre"]
            objets.append((cyl(cx, F(cy), T, 1.0, 2.9) + cyl(cx, F(cy), T + 1.0, 5.6, 2.5)
                           + mf.Manifold.sphere(2.5, 24).translate((cx, F(cy), T + 6.6)), "#ef4444"))
        elif ref == "BZ1":
            cx, cy = c["centre"]
            objets.append((cyl(cx, F(cy), T, 9.5, 6, 48) - cyl(cx, F(cy), T + 8.5, 2, 1.0), "#111827"))
        elif c["genre"] == "jst":
            objets.append((boite(x0, F(y1), T, x1, F(y0), T + 7) - boite(x0 + 0.8, F(y1) + 0.8, T + 2, x1 - 0.8, F(y0) - 1.6, T + 8),
                           "#f5f5f0"))
            for (_, x, y, *_) in c["pads"]:
                objets.append((boite(x - 0.32, F(y) - 0.32, T, x + 0.32, F(y) + 0.32, T + 6.2), "#c9a227"))
    for x, y in C.TROUS:       # entretoises M3 sous la carte
        objets.append((cyl(x, F(y), -10, 10, 2.75, 6) - cyl(x, F(y), -11, 12, 1.6), "#b8bcc2"))
    tc += [(tris(m), rgb(col)) for m, col in objets]
    return [t for t in tc if len(t[0])]


def vues_3d():
    tc = scene()
    fig, axs = plt.subplots(1, 2, figsize=(18, 9.6))
    for ax, (t, el, az) in zip(axs, [("Carte équipée", 40, -62), ("Côté connecteurs (vers les presse-étoupes)", 24, -100)]):
        ax.imshow(rendre(tc, 1000, el, az))
        ax.set_axis_off()
        ax.set_title(t, fontsize=15)
    fig.suptitle("PCB routé : ESP32 DevKit V1 + capteurs sur connecteurs JST-XH", fontsize=18, fontweight="bold", y=0.99)
    plt.tight_layout(rect=[0, 0, 1, 0.94])
    fig.savefig(os.path.join(OUT, "pcb_route_3d.png"), dpi=90, facecolor="white")


def vue_nue():
    """carte nue sans composants, pour voir les pistes en 3D"""
    tc = [t for t in scene()[:4]]
    img = rendre(tc, 1100, 55, -70)
    plt.imsave(os.path.join(OUT, "pcb_route_nue.png"), img)


if __name__ == "__main__":
    quoi = sys.argv[2:] or ["faces", "3d", "nue"]
    if "faces" in quoi:
        faces()
    if "3d" in quoi:
        vues_3d()
    if "nue" in quoi:
        vue_nue()
    print("images ok")
