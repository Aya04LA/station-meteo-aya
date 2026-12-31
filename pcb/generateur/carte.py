"""PCB de la station : placement, pastilles, pistes et vias (mm, origine en haut a gauche, y vers le bas).
Carte 60 x 80 mm, 2 couches : pistes en face avant (F.Cu), plan de masse GND en face arriere (B.Cu).
Brochage conforme a pcb/SCHEMA.md et firmware/include/config.h."""

W, H = 60.0, 80.0
CLEAR = 0.30         # isolement minimal cuivre-cuivre (les fabricants acceptent 0,127 mm ; on garde de la marge)
EDGE = 0.50          # cuivre-bord de carte
TROUS = [(3.5, 3.5), (56.5, 3.5), (3.5, 76.5), (56.5, 76.5)]   # NPTH 3,2 mm
D_TROU = 3.2
R_TETE = 3.0         # zone sans cuivre autour des trous (tete de vis M3 = 5,5 mm)
ANTENNE = (15.0, 0.0, 45.0, 6.0)   # zone sans cuivre sous l'antenne de l'ESP32, sur les 2 faces

P = 2.54
XL, XR, Y0 = 17.3, 42.7, 10.0
XR2 = 40.16          # 2e rangee droite : les ESP32 30 broches existent en 25,4 mm (XR) et en 22,86 mm (XR2)
GAUCHE = ["EN", "VP", "VN", "D34", "D35", "D32", "D33", "D25", "D26", "D27", "D14", "D12", "D13", "GND", "VIN"]
DROITE = ["D23", "D22", "TX0", "RX0", "D21", "D19", "D18", "D5", "TX2", "RX2", "D4", "D2", "D15", "GND", "3V3"]
NET_ESP = {"D34": "LDR", "D35": "PLUIE_AO", "D32": "PLUIE_VCC", "D33": "VBAT_MES", "D25": "BUZZER",
           "D26": "LED", "D27": "PLUIE_DO", "GND": "GND", "VIN": "VIN", "D22": "SCL", "D21": "SDA",
           "D4": "DHT_DATA", "3V3": "+3V3"}


def yb(liste, nom):
    return round(Y0 + P * liste.index(nom), 3)


COMPOSANTS = []   # dict(ref, valeur, genre, pads=[(num, x, y, forme, diam, percage, net)], corps=(x0,y0,x1,y1), haut)


def comp(ref, valeur, genre, pads, corps, haut, **kw):
    COMPOSANTS.append(dict(ref=ref, valeur=valeur, genre=genre, pads=pads, corps=corps, haut=haut, **kw))


# --- U1 : ESP32 sur 2 barrettes femelles ---
pads = []
for i, nom in enumerate(GAUCHE):
    pads.append((str(i + 1), XL, yb(GAUCHE, nom), "rect" if i == 0 else "circle", 1.7, 1.0, NET_ESP.get(nom, "")))
for i, nom in enumerate(DROITE):
    pads.append((str(16 + i), XR, yb(DROITE, nom), "rect" if i == 0 else "circle", 1.7, 1.0, NET_ESP.get(nom, "")))
# memes broches, memes numeros : on soude la barrette droite dans la rangee qui correspond a la carte
for i, nom in enumerate(DROITE):
    pads.append((str(16 + i), XR2, yb(DROITE, nom), "rect" if i == 0 else "circle", 1.7, 1.0, NET_ESP.get(nom, "")))
comp("U1", "ESP32 DevKit V1 30 broches", "esp32", pads, (15.85, -5.0, 44.15, 49.0), 22.0)


# --- connecteurs JST-XH (pas 2,5 mm). Boitier : 2,45 mm au-dela des broches extremes, de -2,35 a +3,4 mm en y ---
def jst(ref, xs, y, nets, noms, valeur):
    """xs : abscisse de chaque broche, dans l'ordre des broches 1..n"""
    pads = [(str(i + 1), x, y, "rect" if i == 0 else "circle", 1.75, 1.0, n) for i, (x, n) in enumerate(zip(xs, nets))]
    comp(ref, valeur, "jst", pads, (min(xs) - 2.45, y - 2.35, max(xs) + 2.45, y + 3.4), 7.0, noms=noms)


def ligne(x0, n, pas=2.5, inverse=False):
    xs = [round(x0 + pas * i, 3) for i in range(n)]
    return xs[::-1] if inverse else xs


jst("J4", ligne(9.25, 4), 75.0, ["PLUIE_VCC", "GND", "PLUIE_AO", "PLUIE_DO"], ["VCC", "GND", "AO", "DO"], "module LM393 (pluie)")
jst("J5", ligne(22.45, 2), 75.0, ["+3V3", "LDR"], ["3V3", "LDR"], "LDR")
jst("J2", ligne(31.05, 4, inverse=True), 75.0, ["+3V3", "GND", "SDA", "SCL"], ["3V3", "GND", "SDA", "SCL"], "BMP280")
jst("J3", ligne(44.65, 3), 75.0, ["+3V3", "DHT_DATA", "GND"], ["3V3", "DAT", "GND"], "DHT22")
# J6 et J1 voisins : meme sens (+ a gauche), pour qu'une inversion des 2 fiches ne mette jamais la polarite a l'envers
jst("J6", ligne(12.6, 2), 66.0, ["VBAT", "GND"], ["VBAT", "GND"], "batterie (mesure)")
jst("J1", ligne(20.3, 2), 66.0, ["VIN", "GND"], ["VIN", "GND"], "alimentation 5 V")


def axial(ref, valeur, a, b, n1, n2):
    (x1, y1), (x2, y2) = a, b
    if y1 == y2:
        corps = (min(x1, x2) + 1.9, y1 - 1.25, max(x1, x2) - 1.9, y1 + 1.25)
    else:
        corps = (x1 - 1.25, min(y1, y2) + 0.65, x1 + 1.25, max(y1, y2) - 0.65)
    comp(ref, valeur, "axial", [("1", x1, y1, "circle", 1.6, 0.8, n1), ("2", x2, y2, "circle", 1.6, 0.8, n2)], corps, 2.5)


axial("R1", "10k", (50.5, 38.0), (50.5, 45.62), "DHT_DATA", "+3V3")
axial("R2", "10k", (27.0, 62.0), (27.0, 69.62), "LDR", "GND")
axial("R3", "100k 1%", (5.0, 35.5), (15.16, 35.5), "VBAT_MES", "VBAT")
axial("R4", "100k 1%", (5.0, 38.5), (12.62, 38.5), "VBAT_MES", "GND")
axial("R5", "220", (8.2, 41.5), (8.2, 49.12), "LED", "LED_A")
comp("C1", "100nF", "ceram", [("1", 5.0, 41.04, "circle", 1.6, 0.8, "VBAT_MES"), ("2", 5.0, 43.58, "circle", 1.6, 0.8, "GND")],
     (3.5, 40.6, 6.5, 44.0), 5.0)
comp("C2", "10uF 16V", "radial", [("1", 44.65, 56.0, "rect", 1.6, 0.8, "+3V3"), ("2", 42.15, 56.0, "circle", 1.6, 0.8, "GND")],
     (40.9, 53.5, 45.9, 58.5), 11.0, diam=5.0, centre=(43.4, 56.0))
comp("D1", "LED rouge 5 mm", "led", [("1", 5.66, 66.0, "rect", 1.6, 0.8, "GND"), ("2", 8.2, 66.0, "circle", 1.6, 0.8, "LED_A")],
     (4.03, 63.1, 9.83, 68.9), 8.6, diam=5.8, centre=(6.93, 66.0))
comp("BZ1", "buzzer actif 12 mm", "buzzer", [("1", 6.6, 53.0, "rect", 2.0, 1.0, "BUZZER"), ("2", 6.6, 60.6, "circle", 2.0, 1.0, "GND")],
     (0.6, 50.8, 12.6, 62.8), 9.5, diam=12.0, centre=(6.6, 56.8))

# --- pistes : (couche, net, largeur, points) ---
SIG, PUI = 0.4, 0.8
PISTES, VIAS = [], []   # via : (x, y, diametre, percage, net)


def piste(net, pts, w=SIG, couche="F.Cu"):
    PISTES.append((couche, net, w, pts))


def y_g(nom):
    return yb(GAUCHE, nom)


def y_d(nom):
    return yb(DROITE, nom)


# cote gauche : colonnes emboitees, la broche la plus haute prend la colonne la plus a l'exterieur
piste("PLUIE_AO", [(XL, y_g("D35")), (1.8, y_g("D35")), (1.8, 72.4)])
VIAS.append((1.8, 72.4, 0.9, 0.4, "PLUIE_AO"))
piste("PLUIE_AO", [(1.8, 72.4), (14.25, 72.4), (14.25, 75.0)], couche="B.Cu")      # passe sous PLUIE_VCC
piste("PLUIE_VCC", [(XL, y_g("D32")), (3.4, y_g("D32")), (3.4, 71.0), (9.25, 71.0), (9.25, 75.0)])
piste("VBAT_MES", [(XL, y_g("D33")), (5.0, y_g("D33")), (5.0, 41.04)])
piste("BUZZER", [(XL, y_g("D25")), (6.6, y_g("D25")), (6.6, 53.0)])
piste("LED", [(XL, y_g("D26")), (8.2, y_g("D26")), (8.2, 41.5)])
piste("LED_A", [(8.2, 49.12), (8.2, 66.0)])
piste("PLUIE_DO", [(XL, y_g("D27")), (9.8, y_g("D27")), (9.8, 69.9), (16.75, 69.9), (16.75, 75.0)])
piste("VBAT", [(15.16, 35.5), (15.16, 61.5), (12.6, 64.06), (12.6, 66.0)], 0.5)
piste("VIN", [(XL, y_g("VIN")), (XL, 57.0), (20.3, 60.0), (20.3, 66.0)], PUI)
piste("LDR", [(XL, y_g("D34")), (24.95, y_g("D34")), (24.95, 75.0)])
piste("LDR", [(24.95, 62.0), (27.0, 62.0)])
# cote droit
piste("SCL", [(XR, y_d("D22")), (31.05, y_d("D22")), (31.05, 75.0)])
piste("SDA", [(XR, y_d("D21")), (33.55, y_d("D21")), (33.55, 75.0)])
piste("DHT_DATA", [(XR, y_d("D4")), (47.15, y_d("D4")), (47.15, 75.0)])
piste("DHT_DATA", [(47.15, 38.0), (50.5, 38.0)])
piste("+3V3", [(XR, y_d("3V3")), (44.65, y_d("3V3") + 1.95), (44.65, 78.0), (22.45, 78.0), (22.45, 75.0)], PUI)
piste("+3V3", [(38.55, 78.0), (38.55, 75.0)], PUI)
piste("+3V3", [(XR, y_d("3V3")), (50.5, 45.62)], 0.6, "B.Cu")      # vers R1, passe sous DHT_DATA
piste("DHT_DATA", [(XR2, y_d("D4")), (XR, y_d("D4"))])
piste("+3V3", [(XR2, y_d("3V3")), (XR, y_d("3V3"))], PUI)

PLAN_NET = "GND"
