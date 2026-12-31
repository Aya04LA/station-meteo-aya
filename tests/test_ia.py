"""B6 : cibles, variables, calibration, correction de biais, inference."""
import numpy as np
import pandas as pd
import pytest

import entrainer_biais as eb
import entrainer_pluie as ep
import inference_edge as ie
import parametres as P


def serie(**colonnes):
    n = len(next(iter(colonnes.values())))
    return pd.DataFrame(colonnes, index=pd.date_range("2026-01-01", periods=n, freq="h", tz="UTC"))


def test_cible_ne_regarde_que_les_3_heures_suivantes():
    y = ep.cible_historique(serie(Precipitation=[0, 0, 0, 0, 0.2, 0, 0, 0, 0]))
    assert y[:6].tolist() == [0, 1, 1, 1, 0, 0]
    assert y[6:].isna().all()


def test_variables_sans_fuite_du_futur():
    rng = np.random.default_rng(0)
    df = serie(Temperature=rng.normal(15, 2, 30), Humidite=rng.uniform(40, 90, 30), Pression=rng.normal(1013, 3, 30))
    avant = ep.caracteristiques(df).iloc[20]
    df.iloc[21:] = 0.0
    pd.testing.assert_series_equal(avant, ep.caracteristiques(df).iloc[20])


def test_point_de_rosee():
    assert ep.point_de_rosee(20, 100) == pytest.approx(20)
    assert ep.point_de_rosee(25, 50) == pytest.approx(13.9, abs=0.1)


def test_calibration_rend_de_vraies_frequences():
    rng = np.random.default_rng(1)
    vraie = rng.uniform(0.02, 0.5, 20000)
    y = (rng.random(20000) < vraie).astype(int)
    trop_haute = 1 / (1 + np.exp(-(ep.logit(vraie) + 1.8)))          # effet des classes ponderees
    p = ep.appliquer_calibration(trop_haute, ep.calibrer(trop_haute, y))
    assert p.mean() == pytest.approx(y.mean(), abs=0.005)
    assert np.abs(p - vraie).mean() < 0.01
    assert (np.argsort(p) == np.argsort(trop_haute)).all()


def donnees_biais(ecart, heures=240, bruit=0.3):
    rng = np.random.default_rng(3)
    index = pd.date_range("2026-01-01", periods=heures, freq="h", tz="UTC")
    api = 15 + 5 * np.sin(2 * np.pi * (index.hour - 9) / 24)
    df = pd.DataFrame({"API_Temperature": api, "API_Humidite": rng.uniform(40, 90, heures),
                       "API_Vent": rng.uniform(0, 20, heures), "API_Nuages": rng.uniform(0, 100, heures),
                       "API_Rayonnement": np.clip(700 * np.sin(np.pi * (index.hour - 6) / 12), 0, None)}, index=index)
    df["Temperature"] = api + ecart(index.hour) + rng.normal(0, bruit, heures)
    df.rename_axis("Date_Heure").to_csv(P.CSV_HORAIRES, date_format="%Y-%m-%dT%H:%M:%SZ")


def rapport_biais():
    import json
    eb.entrainer()
    return json.loads(P.METRIQUES_BIAIS.read_text(encoding="utf-8"))


def test_station_sans_biais_pas_de_faux_gain(dossier):
    donnees_biais(lambda h: 0 * h)
    r = rapport_biais()
    assert r["modele"] in ("api_brute", "ecart_moyen_constant")
    assert abs(r["gain_vs_api_pct"]) < 5


def test_vrai_biais_corrige(dossier):
    donnees_biais(lambda h: 1.5 * ((h > 8) & (h < 18)) - 0.8 * ((h <= 8) | (h >= 18)))
    assert rapport_biais()["gain_vs_api_pct"] > 40


def ecrire_mesures(fin, heures=8):
    index = pd.date_range(end=fin, periods=heures * 12, freq="5min").floor("1s")
    df = pd.DataFrame({c: 0 for c in P.ENTETE_MESURES[1:]}, index=index.rename("Date_Heure"))
    df["seq"], df["Temperature"], df["Humidite"] = range(len(df)), 14.0, 80.0
    df["Pression"] = np.linspace(1015, 1015 - heures, len(df))
    df.to_csv(P.CSV_MESURES, date_format="%Y-%m-%dT%H:%M:%SZ")


class Modele:
    def predict_proba(self, X):
        return np.array([[0.3, 0.7]] * len(X))


class Identite:
    def transform(self, X):
        return X


PAQUET = {"modele": Modele(), "normaliseur": Identite(), "colonnes": ep.COLONNES, "seuil": 0.6, "version": "t", "nom": "t"}


def test_inference_sur_des_mesures_fraiches(dossier):
    ecrire_mesures(pd.Timestamp.now(tz="UTC"))
    r = ie.calculer({"pluie": PAQUET, "biais": None})
    assert (r["proba_pluie_3h"], r["pluie_prevue"], r["tendance"]) == (0.7, True, "baisse")
    assert r["dP_3h"] == pytest.approx(-3, abs=0.1)
    ie.enregistrer(r)
    ie.enregistrer(r)
    assert pd.read_csv(P.CSV_PREVISIONS_PLUIE)["Pluie_prevue"].tolist() == [1, 1]


def test_pas_de_prevision_sur_de_vieilles_mesures(dossier):
    ecrire_mesures(pd.Timestamp.now(tz="UTC") - pd.Timedelta(hours=2))
    r = ie.calculer({"pluie": PAQUET, "biais": None})
    assert r["proba_pluie_3h"] is None and r["pluie_prevue"] is None


def test_pas_de_prevision_avec_moins_de_6_h(dossier):
    ecrire_mesures(pd.Timestamp.now(tz="UTC"), heures=4)
    assert ie.calculer({"pluie": PAQUET, "biais": None})["proba_pluie_3h"] is None


def test_ancien_fichier_de_previsions_garde_a_part(dossier):
    P.CSV_PREVISIONS_PLUIE.write_text("Date_Heure,Proba_pluie_3h\n2026-12-20T00:00:00Z,0.5\n")
    ie.enregistrer(ie.calculer({"pluie": None, "biais": None}))
    assert len(list(P.DOSSIER_DONNEES.glob("previsions_pluie_avant_*.csv"))) == 1
    assert len(pd.read_csv(P.CSV_PREVISIONS_PLUIE)) == 1


def test_heure_absente_du_cache_ne_decale_pas_les_autres(dossier, monkeypatch):
    t = pd.Timestamp.now(tz="UTC").floor("1h")
    lignes = [dict(Date_Heure=(t + pd.Timedelta(hours=h)).isoformat(), Temperature=10.0 + h, Humidite=50, Vent=1,
                   Nuages=1, Rayonnement=1) for h in (0, 1, 3)]
    monkeypatch.setattr(ie.open_meteo, "prevision_prochaines_heures", lambda n: lignes)
    assert ie.temperature_corrigee(None)[0] == {"h1": 11.0, "h2": None, "h3": 13.0}
