"""Le PCB : les fichiers publies doivent donner une carte sans court-circuit, et les controles doivent voir une erreur."""
import shutil
import sys
from pathlib import Path

import pytest

shapely = pytest.importorskip("shapely")
PCB = Path(__file__).parents[1] / "pcb"
sys.path.insert(0, str(PCB / "generateur"))
import carte  # noqa: E402
import geo  # noqa: E402
import verifier_gerbers as vg  # noqa: E402


def test_les_gerber_publies_sont_sans_court_circuit():
    assert vg.verifier(PCB / "fabrication", verbose=False) == []


def test_la_carte_decrite_respecte_les_regles():
    erreurs, plan = geo.drc(verbose=False)
    assert erreurs == []
    assert plan.geom_type == "Polygon"


def test_le_controle_voit_un_plan_de_masse_qui_touche_une_broche(monkeypatch):
    """C'etait le defaut de la v1 : les rayons du plan GND touchaient les broches voisines, et rien ne le signalait."""
    vrai = geo.plan_masse

    def trop_grand(obj):
        plan, ilots, thermo = vrai(obj)
        return plan.buffer(0.35), ilots, thermo
    monkeypatch.setattr(geo, "plan_masse", trop_grand)
    assert any("plan GND" in e for e in geo.drc(verbose=False)[0])


def test_la_relecture_voit_un_court_circuit_et_une_coupure(tmp_path):
    d = tmp_path / "fabrication"
    shutil.copytree(PCB / "fabrication", d)
    dessus = d / "station_meteo-F_Cu.gtl"
    texte = dessus.read_text()
    x, y = 20.3, carte.H - 66.0          # pont entre J1.1 (VIN) et J1.2 (GND)
    pont = f"%ADD99C,0.5*%\nD99*\nX{x * 1e6:.0f}Y{y * 1e6:.0f}D02*\nX{(x + 2.5) * 1e6:.0f}Y{y * 1e6:.0f}D01*\nM02*"
    dessus.write_text(texte.replace("M02*", pont))
    assert any(e.startswith("COURT-CIRCUIT : GND, VIN") for e in vg.verifier(d, verbose=False))
    coupe = f"%ADD99C,3.0*%\n%LPC*%\nD99*\nX{17.3 * 1e6:.0f}Y{(carte.H - 53) * 1e6:.0f}D03*\nM02*"
    dessus.write_text(texte.replace("M02*", coupe))
    assert "VIN coupe en 2 parties" in vg.verifier(d, verbose=False)


def test_brochage_du_contrat():
    """CONTRAT_INTERFACE.md, paragraphe 5"""
    attendu = {"DHT_DATA": "D4", "SDA": "D21", "SCL": "D22", "LDR": "D34", "PLUIE_AO": "D35", "PLUIE_DO": "D27",
               "PLUIE_VCC": "D32", "VBAT_MES": "D33", "BUZZER": "D25", "LED": "D26"}
    assert {n: b for b, n in carte.NET_ESP.items() if n in attendu} == attendu
    assert (carte.W, carte.H, carte.D_TROU) == (60, 80, 3.2)
    xs, ys = sorted({x for x, _ in carte.TROUS}), sorted({y for _, y in carte.TROUS})
    assert (xs[1] - xs[0], ys[1] - ys[0]) == (53, 73)


def test_les_deux_largeurs_d_esp32():
    assert round(carte.XR - carte.XL, 2) == 25.4
    assert round(carte.XR2 - carte.XL, 2) == 22.86
    u1 = next(c for c in carte.COMPOSANTS if c["ref"] == "U1")["pads"]
    assert [(p[0], p[2], p[6]) for p in u1[15:30]] == [(p[0], p[2], p[6]) for p in u1[30:]]


def test_j1_et_j6_ont_le_meme_sens():
    """Voisins et identiques : une inversion des fiches ne doit pas inverser + et -."""
    j = {c["ref"]: c["pads"] for c in carte.COMPOSANTS}
    for ref, plus in (("J1", "VIN"), ("J6", "VBAT")):
        (_, x1, *_, n1), (_, x2, *_, n2) = j[ref]
        assert x1 < x2 and (n1, n2) == (plus, "GND")
