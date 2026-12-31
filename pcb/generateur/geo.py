"""Geometrie du cuivre (shapely) et verification des regles (DRC) du PCB."""
import itertools
import sys
from shapely.geometry import Point, LineString, box, Polygon
from shapely.ops import unary_union
import carte as C

RES = 32


def pad_geo(x, y, forme, d):
    if forme == "rect":
        return box(x - d / 2, y - d / 2, x + d / 2, y + d / 2)
    return Point(x, y).buffer(d / 2, RES)


def objets():
    """liste de (couche, net, geometrie, etiquette)"""
    obj = []
    for c in C.COMPOSANTS:
        for num, x, y, forme, d, perc, net in c["pads"]:
            g = pad_geo(x, y, forme, d)
            n = net or f"(libre {c['ref']}.{num})"
            for couche in ("F.Cu", "B.Cu"):
                obj.append((couche, n, g, f"{c['ref']}.{num}"))
    for x, y, d, perc, net in C.VIAS:
        for couche in ("F.Cu", "B.Cu"):
            obj.append((couche, net, Point(x, y).buffer(d / 2, RES), f"via({x},{y})"))
    for couche, net, w, pts in C.PISTES:
        for a, b in zip(pts, pts[1:]):
            obj.append((couche, net, LineString([a, b]).buffer(w / 2, RES), f"piste {net} {a}->{b}"))
    return obj


def carte_contour():
    """contour de la carte 60 x 80, coins arrondis R3"""
    return box(3, 3, C.W - 3, C.H - 3).buffer(3, RES)


def zone_cuivre():
    return carte_contour().buffer(-C.EDGE, RES)


def zone_interdite():
    z = [Point(x, y).buffer(C.R_TETE, RES) for x, y in C.TROUS]
    z.append(box(*C.ANTENNE))
    return unary_union(z)


def plan_masse(obj):
    """Plan GND en face arriere : contour retreci, moins les zones interdites, moins l'isolement autour du cuivre
    d'un autre net, plus des pastilles GND reliees par 4 rayons (thermique)."""
    contour = zone_cuivre()
    autres = [g.buffer(C.CLEAR, RES) for couche, net, g, _ in obj if couche == "B.Cu" and net != C.PLAN_NET]
    plan = contour.difference(zone_interdite()).difference(unary_union(autres))
    thermo = []
    for c in C.COMPOSANTS:
        for num, x, y, forme, d, perc, net in c["pads"]:
            if net != C.PLAN_NET:
                continue
            pg = pad_geo(x, y, forme, d)
            plan = plan.difference(pg.buffer(C.CLEAR, RES))
            r = d / 2 + C.CLEAR + 0.4
            rayons = [LineString([(x - r, y), (x + r, y)]).buffer(0.25, 8), LineString([(x, y - r), (x, y + r)]).buffer(0.25, 8)]
            thermo.append(unary_union([pg] + rayons).intersection(contour))
    # les rayons sont coupes a leur tour : sans cela, ils touchent la broche voisine (pas de 2,5 mm) = court-circuit
    plan = unary_union([plan] + thermo).difference(unary_union(autres))
    # retire les ilots qui ne touchent aucune pastille GND (cuivre mort)
    pads_gnd = [pad_geo(x, y, f, d) for c in C.COMPOSANTS for (_, x, y, f, d, _, n) in c["pads"] if n == C.PLAN_NET]
    morceaux = list(plan.geoms) if plan.geom_type == "MultiPolygon" else [plan]
    gardes = [m for m in morceaux if any(m.intersects(p) for p in pads_gnd)]
    return unary_union(gardes), len(morceaux) - len(gardes), thermo


def drc(verbose=True):
    obj = objets()
    erreurs = []
    # 1. isolement entre nets differents, meme couche
    for couche in ("F.Cu", "B.Cu"):
        L = [o for o in obj if o[0] == couche]
        for (_, n1, g1, e1), (_, n2, g2, e2) in itertools.combinations(L, 2):
            if n1 != n2:
                d = g1.distance(g2)
                if d < C.CLEAR - 1e-6:
                    erreurs.append(f"[{couche}] isolement {d:.3f} mm < {C.CLEAR} : {e1} / {e2}")
    # 2. bord de carte, trous de fixation, antenne
    contour = zone_cuivre()
    zi = zone_interdite()
    for couche, n, g, e in obj:
        if not contour.contains(g):
            erreurs.append(f"[{couche}] trop pres du bord : {e}")
        if g.intersects(zi):
            erreurs.append(f"[{couche}] dans une zone interdite (trou de vis ou antenne) : {e}")
    # 3. anneau de cuivre autour des percages
    for c in C.COMPOSANTS:
        for num, x, y, forme, d, perc, net in c["pads"]:
            if (d - perc) / 2 < 0.3:
                erreurs.append(f"anneau trop fin {c['ref']}.{num}")
    for x, y, d, perc, net in C.VIAS:
        if (d - perc) / 2 < 0.2:
            erreurs.append(f"anneau de via trop fin ({x},{y})")
    # 4. plan de masse
    plan, ilots_morts, _ = plan_masse(obj)
    for couche, n, g, e in obj:
        if couche == "B.Cu" and n != C.PLAN_NET and plan.distance(g) < C.CLEAR - 1e-3:
            erreurs.append(f"[B.Cu] plan GND a {plan.distance(g):.3f} mm < {C.CLEAR} : {e}")
    nb_plan = 1 if plan.geom_type == "Polygon" else len(plan.geoms)
    # 5. continuite de chaque net (les pastilles traversantes et les vias relient les 2 couches)
    nets = sorted({n for _, n, _, _ in obj if not n.startswith("(libre")})
    for net in nets:
        morceaux = []
        for couche in ("F.Cu", "B.Cu"):
            geos = [g for c2, n, g, _ in obj if c2 == couche and n == net]
            if net == C.PLAN_NET and couche == "B.Cu":
                geos.append(plan)
            u = unary_union(geos)
            for m in (u.geoms if u.geom_type == "MultiPolygon" else [u]):
                morceaux.append((couche, m))
        # graphe : 2 morceaux sont relies s'ils sont sur la meme couche et se touchent (deja fusionnes),
        # ou s'ils partagent un percage (pastille traversante ou via)
        trous = [Point(x, y) for c in C.COMPOSANTS for (_, x, y, _, _, _, n) in c["pads"] if n == net]
        trous += [Point(x, y) for (x, y, _, _, n) in C.VIAS if n == net]
        parent = list(range(len(morceaux)))

        def f(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        for t in trous:
            ids = [i for i, (_, m) in enumerate(morceaux) if m.buffer(1e-3).contains(t)]
            for i in ids[1:]:
                parent[f(i)] = f(ids[0])
        groupes = {f(i) for i, (_, m) in enumerate(morceaux) if any(m.buffer(1e-3).contains(t) for t in trous)}
        if len(groupes) != 1:
            erreurs.append(f"net {net} coupe en {len(groupes)} parties")
        # tout morceau de cuivre doit porter au moins un percage du net (pas de piste en l'air)
        for i, (couche, m) in enumerate(morceaux):
            if not any(m.buffer(1e-3).contains(t) for t in trous):
                erreurs.append(f"net {net} : morceau isole sur {couche} autour de {m.representative_point()}")
    # 6. boitiers des composants (hors ESP32) : pas de chevauchement, ni avec les tetes de vis
    corps = [(c["ref"], box(*c["corps"])) for c in C.COMPOSANTS if c["ref"] != "U1"]
    for (r1, b1), (r2, b2) in itertools.combinations(corps, 2):
        if b1.intersection(b2).area > 1e-6:
            erreurs.append(f"boitiers qui se chevauchent : {r1} / {r2}")
    tetes = unary_union([Point(x, y).buffer(2.75 + 0.2, RES) for x, y in C.TROUS])
    for r, b in corps:
        if b.intersects(tetes):
            erreurs.append(f"boitier {r} sous une tete de vis")
        if not carte_contour().contains(b):
            erreurs.append(f"boitier {r} deborde de la carte")
    # 7. rien sous l'ESP32 sauf des pistes (le module est sur barrettes de 8,5 mm)
    u1 = box(15.85, -5, 44.15, 49.0)
    for r, b in corps:
        if b.intersects(u1):
            erreurs.append(f"{r} sous le module ESP32")
    # distance minimale atteinte, pour le rapport
    dmin = min(g1.distance(g2) for couche in ("F.Cu", "B.Cu")
               for (c1, n1, g1, _), (c2, n2, g2, _) in itertools.combinations([o for o in obj if o[0] == couche], 2) if n1 != n2)
    dplan = min(plan.distance(g) for couche, n, g, _ in obj if couche == "B.Cu" and n != C.PLAN_NET)
    if verbose:
        print(f"{len(obj)} objets cuivre, {len(nets)} nets, plan de masse en {nb_plan} morceau(x), "
              f"{ilots_morts} ilot(s) mort(s) retire(s), isolement minimal {dmin:.3f} mm entre pistes, {dplan:.3f} mm avec le plan")
        print("\n".join(erreurs) if erreurs else "DRC : aucune erreur")
    return erreurs, plan


if __name__ == "__main__":
    e, _ = drc()
    sys.exit(1 if e else 0)
