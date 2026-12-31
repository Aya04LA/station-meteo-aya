"""B4 et B5 : client Open-Meteo, lecture tolerante, nettoyage et alignement."""
import json
import time

import numpy as np
import pandas as pd
import pytest
import requests

import nettoyage
import open_meteo as om
import parametres as P
from lecture import lire_csv


def mesures(debut="2026-12-20", heures=24, pas=5, t=lambda h: 15 + 0 * h):
    index = pd.date_range(debut, periods=heures * 60 // pas, freq=f"{pas}min", tz="UTC")
    h = (index - index[0]).total_seconds().to_numpy() / 3600
    df = pd.DataFrame({c: np.nan for c in P.ENTETE_MESURES[1:]}, index=index)
    df["seq"], df["Temperature"], df["Humidite"] = range(len(df)), t(h), 70.0
    df["Pression"], df["Pluie"] = 1010.0 + h, 0
    return df.rename_axis("Date_Heure")


# ---------- lecture ----------
def test_lire_csv_ignore_les_lignes_abimees(tmp_path):
    f = tmp_path / "m.csv"
    f.write_text("Date_Heure,seq,Temperature\n2026-12-20T00:00:00Z,1,14\n2026-12-20T00:05\n"
                 "2026-12-2T00:10:00Z,3,15,9,9,9\n\x00\x00\n2026-12-20T00:15:00Z,4,16\n", encoding="utf-8")
    assert lire_csv(f)["seq"].astype(int).tolist() == [1, 4]


@pytest.mark.parametrize("contenu", [None, "", "\n", "Date_Heure,seq\n", "autre\n1\n"])
def test_lire_csv_sans_donnees(tmp_path, contenu):
    f = tmp_path / "m.csv"
    if contenu is not None:
        f.write_text(contenu, encoding="utf-8")
    assert lire_csv(f) is None


# ---------- nettoyage ----------
def test_heure_centree_comme_l_api():
    """Temperature qui monte de 1 degC par heure : a 10:00 il faut 10, pas 10,5."""
    h = nettoyage.horaire(mesures(t=lambda h: h))
    assert h.loc["2026-12-20T10:00:00Z", "Temperature"] == pytest.approx(10, abs=0.05)


def test_pluie_de_l_heure_ecoulee():
    df = mesures()
    df.loc["2026-12-20T09:20:00Z", "Pluie"] = 1
    pluie = nettoyage.horaire(df)["Pluie"]
    assert pluie[pluie == 1].index.tolist() == [pd.Timestamp("2026-12-20T10:00:00Z")]


def test_trous_courts_combles_longs_laisses_vides():
    df = mesures(heures=48)
    court = (df.index >= "2026-12-20T05:30:00Z") & (df.index < "2026-12-20T07:30:00Z")
    long = (df.index >= "2026-12-20T12:30:00Z") & (df.index < "2026-12-20T18:30:00Z")
    h = nettoyage.horaire(df[~(court | long)])
    assert h.loc["2026-12-20T06:00:00Z":"2026-12-20T07:00:00Z", "Pression"].notna().all()
    assert h.loc["2026-12-20T13:00:00Z":"2026-12-20T18:00:00Z", "Pression"].isna().all()


def test_pic_isole_et_doublons():
    df = mesures().reset_index()
    df.loc[50, "Temperature"] = 40.0
    propre, rapport = nettoyage.nettoyer(pd.concat([df, df.iloc[[3]]]).sort_values("Date_Heure"))
    assert (rapport["doublons"], rapport["pics_temperature"]) == (1, 1)
    assert propre["Temperature"].max() == 15


def test_grille_glissante_donne_les_vrais_ecarts():
    """Derniere mesure a 10:35 : dP sur 1, 3 et 6 heures entieres, sans attendre 11:00."""
    df = mesures().loc[:"2026-12-20T10:35:00Z"]
    g = nettoyage.tendance_pression(nettoyage.grille_glissante(df))
    assert g.index[-1] == pd.Timestamp("2026-12-20T10:35:00Z")
    assert g["dP_1h"].iloc[-1] == pytest.approx(1) and g["dP_3h"].iloc[-1] == pytest.approx(3)


def test_api_la_prevision_la_plus_recente_sans_futur(dossier):
    P.CSV_API.write_text(",".join(om.ENTETE) + "\n"
                         "2026-12-20T08:00:00Z,2026-12-20T10:00:00Z,best_match,11,,,,,,,\n"
                         "2026-12-20T10:20:00Z,2026-12-20T10:00:00Z,best_match,12,,,,,,,\n"
                         "2026-12-20T10:50:00Z,2026-12-20T10:00:00Z,best_match,99,,,,,,,\n", encoding="utf-8")
    assert nettoyage.charger_api()["API_Temperature"].tolist() == [12]


# ---------- Open-Meteo ----------
class Reponse:
    def __init__(self, code=200, donnees=None, texte=""):
        self.status_code, self.donnees, self.text = code, donnees, texte

    def json(self):
        if self.donnees is None:
            raise ValueError("pas du JSON")
        return self.donnees


BONNE = {"hourly": {"time": ["2026-12-20T10:00"], "temperature_2m_best_match": [12.5]}}


@pytest.fixture
def api(dossier, monkeypatch):
    appels = []
    reponses = []

    def get(*a, **k):
        appels.append(time.time())
        r = reponses.pop(0) if reponses else Reponse(donnees=BONNE)
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(om.requests, "get", get)
    monkeypatch.setattr(om.time, "sleep", lambda s: None)
    return appels, reponses


def vieillir(minutes):
    for f in (P.CACHE_API, P.ESSAI_API):
        if f.exists():
            d = json.loads(f.read_text())
            d["horodatage"] -= 60 * minutes
            f.write_text(json.dumps(d))


def test_une_requete_par_quart_d_heure(api):
    appels, _ = api
    assert om.obtenir_prevision()[1] is True
    vieillir(14)
    assert om.obtenir_prevision()[1] is False
    vieillir(2)
    assert om.obtenir_prevision()[1] is True
    assert len(appels) == 2


@pytest.mark.parametrize("mauvaise", [Reponse(429, texte="Daily limit"), Reponse(500), Reponse(200, {"error": True}),
                                      Reponse(200), Reponse(200, {"hourly": {"time": []}})])
def test_mauvaise_reponse_garde_l_ancienne_et_attend(api, mauvaise):
    appels, reponses = api
    om.obtenir_prevision()
    vieillir(16)
    reponses.append(mauvaise)
    cache, nouvelle = om.obtenir_prevision()
    assert not nouvelle and cache["donnees"] == BONNE
    om.obtenir_prevision()                      # redemarrage du service : pas de nouvelle requete
    vieillir(16)
    om.obtenir_prevision()                      # apres 1 echec : 30 min d'attente
    assert len(appels) == 2
    vieillir(15)
    assert om.obtenir_prevision()[1] is True


def test_reseau_coupe_trois_essais_puis_on_attend_le_cycle(api):
    appels, reponses = api
    reponses += [requests.ConnectionError("coupe")] * 3
    assert om.obtenir_prevision() == (None, False)
    assert len(appels) == 3


@pytest.mark.parametrize("contenu", ["", "{", "[]", '{"horodatage": 1}', '{"horodatage": 1, "donnees": {}}'])
def test_cache_abime(dossier, contenu):
    P.CACHE_API.write_text(contenu)
    assert om.lire_cache() is None
    assert om.prevision_prochaines_heures() == []
