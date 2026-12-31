"""B7 : ce que voit une personne devant la page, y compris quand quelque chose est en panne."""
import os
import sys
from pathlib import Path

import pandas as pd
import pytest

import parametres as P

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
PAGE = Path(__file__).parents[1] / "dashboard" / "pages" / "temps_reel.py"


@pytest.fixture
def page(tmp_path, monkeypatch):
    donnees = tmp_path / "donnees"
    donnees.mkdir()
    monkeypatch.setenv("METEO_DIR", str(tmp_path))
    connu = sys.modules.pop("parametres"), sys.modules.pop("nettoyage", None)

    def ouvrir():
        import streamlit
        streamlit.cache_data.clear()
        a = AppTest.from_file(str(PAGE), default_timeout=60).run()
        assert not a.exception, [e.message for e in a.exception]
        return a
    yield donnees, ouvrir
    sys.modules["parametres"] = connu[0]
    if connu[1]:
        sys.modules["nettoyage"] = connu[1]


def mesures(donnees, age_min=2, **derniere):
    fin = pd.Timestamp.now(tz="UTC") - pd.Timedelta(minutes=age_min)
    df = pd.DataFrame({"Date_Heure": pd.date_range(end=fin, periods=40, freq="5min")})
    for c, v in zip(P.ENTETE_MESURES[1:], (1, 14.6, 71.2, 1012.4, 14.9, 70.2, 3610, 0, 3.94, -67)):
        df[c] = float(v)
    for c, v in derniere.items():
        df.loc[39, c] = v
    df.to_csv(donnees / "mesures.csv", index=False, date_format="%Y-%m-%dT%H:%M:%SZ")


def prevision(donnees, age_min=1, prevue=1):
    t = (pd.Timestamp.now(tz="UTC") - pd.Timedelta(minutes=age_min)).strftime("%Y-%m-%dT%H:%M:%SZ")
    (donnees / "previsions_pluie.csv").write_text(
        "Date_Heure,Proba_pluie_3h,dP_1h,dP_3h,Tendance,API_h1,API_h2,API_h3,Corrigee_h1,Corrigee_h2,Corrigee_h3,"
        f"Pluie_prevue\n{t},0.35,-0.5,-1.8,baisse,,,,,,,{prevue}\n")


def textes(a):
    return " ".join(e.value for t in (a.error, a.warning, a.info, a.caption) for e in t)


def test_station_en_ligne(page):
    donnees, ouvrir = page
    mesures(donnees)
    prevision(donnees)
    a = ouvrir()
    valeurs = {m.label: m.value for m in a.metric}
    assert valeurs["Pression"] == "1012.4 hPa" and valeurs["Pluie"] == "non"
    assert "en ligne" in textes(a) and "Risque de pluie dans les 3 h" in textes(a)


def test_le_seuil_est_celui_du_modele(page):
    donnees, ouvrir = page
    mesures(donnees)
    prevision(donnees, prevue=0)
    assert "Risque de pluie" not in textes(ouvrir())


def test_vieille_pluie_jamais_montree_comme_actuelle(page):
    donnees, ouvrir = page
    mesures(donnees, age_min=3 * 1440, Pluie=1)
    prevision(donnees, age_min=2 * 1440)
    t = textes(ouvrir())
    assert "hors ligne depuis 3 jours" in t
    assert "Il pleut" not in t and "Risque de pluie" not in t


def test_vieille_prevision_ignoree(page):
    donnees, ouvrir = page
    mesures(donnees)
    prevision(donnees, age_min=45)
    assert "Risque de pluie" not in textes(ouvrir())


def test_capteurs_muets_nommes(page):
    donnees, ouvrir = page
    mesures(donnees, Temperature=None, Pluie=None)
    a = ouvrir()
    assert "Pas de valeur valide : **Température, Pluie**" in textes(a)
    assert {m.label: m.value for m in a.metric}["Pluie"] == "—"


def test_horloge_en_avance(page):
    donnees, ouvrir = page
    mesures(donnees, age_min=-600)
    assert "10 h dans le futur" in textes(ouvrir())


@pytest.mark.parametrize("contenu", [None, "", "Date_Heure,seq\n", "n'importe quoi"])
def test_pas_encore_de_mesures(page, contenu):
    donnees, ouvrir = page
    if contenu is not None:
        (donnees / "mesures.csv").write_text(contenu)
    assert "Aucune mesure" in textes(ouvrir())


def test_ligne_abimee(page):
    donnees, ouvrir = page
    mesures(donnees)
    with open(donnees / "mesures.csv", "a") as f:
        f.write("2026-12-31T1" + "2026-12-31T12:00:00Z,4,1,1,1,1,1,1,1,1,1,1,1,1\n")
    assert "en ligne" in textes(ouvrir())


def test_donnees_simulees_annoncees(page):
    donnees, ouvrir = page
    mesures(donnees)
    assert "données simulées" not in textes(ouvrir())
    (donnees.parent / "DEMO").touch()
    assert "données simulées" in textes(ouvrir())
