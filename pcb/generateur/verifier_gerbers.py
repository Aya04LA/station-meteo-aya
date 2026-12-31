"""Relit les Gerber et les percages DEJA ECRITS, sans passer par geo.py, et reconstruit le cuivre reel.
Controle le fichier qui part chez le fabricant : chaque net d'un seul tenant, aucun court-circuit, isolement, zip.
Usage : python verifier_gerbers.py ../fabrication"""
import os
import re
import sys
import zipfile
from shapely.geometry import Point, LineString, Polygon, box
from shapely.ops import unary_union
from shapely.strtree import STRtree
import carte as C


def lire_gerber(chemin):
    """cuivre d'une couche (RS-274X : pastilles C et R, traits, regions, polarite), en mm, y vers le bas"""
    ouvertures, cuivre, couche, sombre = {}, Polygon(), [], True
    outil = region = None
    x = y = 0.0

    def vider():
        nonlocal cuivre, couche
        u = unary_union(couche)
        cuivre, couche = (cuivre.union(u) if sombre else cuivre.difference(u)), []

    texte = open(chemin).read()
    assert "%FSLAX46Y46*%" in texte and "%MOMM*%" in texte, "format Gerber inattendu"
    for cmd in re.findall(r"%([^%]*)\*%|([^*%\s]+)\*", texte):
        etendue, cmd = cmd
        if etendue:
            if m := re.fullmatch(r"ADD(\d+)([CR]),([\d.]+)(?:X([\d.]+))?", etendue):
                ouvertures[int(m[1])] = (m[2], float(m[3]), float(m[4] or m[3]))
            elif etendue in ("LPD", "LPC"):
                vider()
                sombre = etendue == "LPD"
            elif not etendue.startswith(("TF.", "FS", "MO")):
                raise ValueError(f"commande Gerber inconnue : {etendue}")
            continue
        if cmd == "G36":
            region = []
        elif cmd == "G37":
            couche.append(Polygon(region).buffer(0))
            region = None
        elif m := re.fullmatch(r"X(-?\d+)Y(-?\d+)D0([123])", cmd):
            nx, ny = int(m[1]) / 1e6, C.H - int(m[2]) / 1e6
            if region is not None:
                region.append((nx, ny))
            elif m[3] == "1":
                assert outil[0] == "C", "trait avec une ouverture non ronde"
                couche.append(LineString([(x, y), (nx, ny)]).buffer(outil[1] / 2, 32))
            elif m[3] == "3":
                f, a, b = outil
                couche.append(Point(nx, ny).buffer(a / 2, 32) if f == "C" else box(nx - a / 2, ny - b / 2, nx + a / 2, ny + b / 2))
            x, y = nx, ny
        elif m := re.fullmatch(r"D(\d+)", cmd):
            outil = ouvertures[int(m[1])]
        elif cmd not in ("G01", "M02"):
            raise ValueError(f"commande Gerber inconnue : {cmd}")
    vider()
    return cuivre


def lire_percages(chemin):
    outils, d, trous = {}, None, []
    for ligne in open(chemin):
        if m := re.fullmatch(r"T(\d+)C([\d.]+)\s*", ligne):
            outils[m[1]] = float(m[2])
        elif m := re.fullmatch(r"T(\d+)\s*", ligne):
            d = outils[m[1]]
        elif m := re.fullmatch(r"X(-?[\d.]+)Y(-?[\d.]+)\s*", ligne):
            trous.append((float(m[1]), C.H - float(m[2]), d))
    return trous


def verifier(dossier, verbose=True):
    base = os.path.join(dossier, "station_meteo")
    erreurs = []
    morceaux = []                                    # tous les morceaux de cuivre des 2 couches
    faces = {}
    for nom in ("F_Cu.gtl", "B_Cu.gbl"):
        g = lire_gerber(f"{base}-{nom}")
        faces[nom] = list(g.geoms) if g.geom_type == "MultiPolygon" else [g]
        morceaux += faces[nom]
    parent = list(range(len(morceaux)))

    def racine(i):
        while parent[i] != i:
            i = parent[i]
        return i

    # les trous metallises relient les 2 faces
    trous = lire_percages(f"{base}-PTH.drl")
    au_trou = {}
    for x, y, d in trous:
        bague = Point(x, y).buffer(d / 2 + 0.05)
        ids = [i for i, m in enumerate(morceaux) if m.contains(bague)]
        if len(ids) != 2:
            erreurs.append(f"trou ({x:.2f}, {y:.2f}) : cuivre sur {len(ids)} face(s) au lieu de 2")
        for i in ids[1:]:
            parent[racine(i)] = racine(ids[0])
        if ids:
            au_trou[round(x, 2), round(y, 2)] = ids[0]
    # un net = un seul groupe de cuivre, et un groupe = un seul net
    attendu = [(c["ref"] + "." + p[0], p[1], p[2], p[6]) for c in C.COMPOSANTS for p in c["pads"]]
    if len(trous) != len(attendu) + len(C.VIAS):
        erreurs.append(f"{len(trous)} trous metallises au lieu de {len(attendu) + len(C.VIAS)}")
    net_du_groupe, groupes_du_net, libres = {}, {}, {}
    for broche, x, y, net in attendu:
        i = au_trou.get((round(x, 2), round(y, 2)))
        if i is None:
            erreurs.append(f"{broche} : pas de pastille percee")
            continue
        r = racine(i)
        net_du_groupe.setdefault(r, set()).add(net or f"libre {broche}")
        if net:
            groupes_du_net.setdefault(net, set()).add(r)
    for nets in net_du_groupe.values():
        if len(nets) > 1:
            erreurs.append("COURT-CIRCUIT : " + ", ".join(sorted(nets)))
    for net, g in groupes_du_net.items():
        if len(g) > 1:
            erreurs.append(f"{net} coupe en {len(g)} parties")
    for i in range(len(morceaux)):
        if racine(i) not in net_du_groupe:
            erreurs.append(f"cuivre relie a rien vers {morceaux[i].representative_point()}")
    # isolement entre deux morceaux separes d'une meme face
    dmin = 99.0
    for geos in faces.values():
        arbre = STRtree(geos)
        for i, g in enumerate(geos):
            for j in arbre.query(g.buffer(1)):
                if j != i:
                    dmin = min(dmin, g.distance(geos[j]))
    if dmin < C.CLEAR - 2e-3:
        erreurs.append(f"isolement {dmin:.3f} mm < {C.CLEAR}")
    # trous de fixation
    fixation = sorted((round(x, 2), round(y, 2)) for x, y, d in lire_percages(f"{base}-NPTH.drl") if d == C.D_TROU)
    if fixation != sorted(C.TROUS):
        erreurs.append(f"trous de fixation : {fixation}")
    # le zip envoye au fabricant contient exactement ces fichiers
    fichiers = sorted(f for f in os.listdir(dossier) if not f.endswith(".zip"))
    with zipfile.ZipFile(os.path.join(dossier, "station_meteo_gerbers.zip")) as z:
        if sorted(z.namelist()) != fichiers or any(z.read(f) != open(os.path.join(dossier, f), "rb").read() for f in fichiers):
            erreurs.append("le zip ne correspond pas aux fichiers du dossier")
    if verbose:
        print(f"relecture des Gerber : {len(groupes_du_net)} nets, isolement minimal {dmin:.3f} mm")
        print("\n".join(erreurs) if erreurs else "Gerber conformes : aucun court-circuit, aucune coupure")
    return erreurs


if __name__ == "__main__":
    sys.exit(1 if verifier(sys.argv[1] if len(sys.argv) > 1 else "../fabrication") else 0)
