# ==================================================
# B6 : CORRECTION DE BIAIS API -> LOCAL (temperature)
# L'API Open-Meteo donne une temperature pour une maille de plusieurs km.
# La station mesure la temperature reelle du site. On apprend l'ecart
#     ecart = T_mesuree - T_API
# en fonction de l'heure et des conditions donnees par l'API (vent, nuages,
# rayonnement, humidite). Temperature corrigee = T_API + ecart predit.
# Seules des variables de l'API sont utilisees : la correction s'applique
# donc aussi aux heures futures (+1, +2, +3 h).
#
# Entree : donnees_horaires.csv (nettoyage.py) ; il faut au moins 3 jours
# de mesures alignees avec l'API.
# Utilisation : python3 entrainer_biais.py
# ==================================================

import json
import pickle
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "serveur"))
import parametres as P  # noqa: E402

VERSION = "v1"
MIN_HEURES = 72
COLONNES = ["heure_sin", "heure_cos", "API_Temperature", "API_Humidite",
            "API_Vent", "API_Nuages", "API_Rayonnement"]


def caracteristiques(df):
    """df indexe par l'heure UTC, avec les colonnes API_* de nettoyage.py."""
    X = pd.DataFrame(index=df.index)
    heure = df.index.hour
    X["heure_sin"] = np.sin(2 * np.pi * heure / 24)
    X["heure_cos"] = np.cos(2 * np.pi * heure / 24)
    for c in COLONNES[2:]:
        X[c] = pd.to_numeric(df[c], errors="coerce")
    return X[COLONNES]


def mae(a, b):
    return round(float(np.mean(np.abs(np.asarray(a) - np.asarray(b)))), 3)


def entrainer():
    P.creer_dossiers()
    if not P.CSV_HORAIRES.exists():
        raise SystemExit("Lancer d'abord donnees/nettoyage.py")
    df = pd.read_csv(P.CSV_HORAIRES, index_col="Date_Heure", parse_dates=True)
    X = caracteristiques(df)
    ecart = df["Temperature"] - df["API_Temperature"]
    ok = X.notna().all(axis=1) & ecart.notna()
    X, ecart, api = X[ok], ecart[ok], df.loc[ok, "API_Temperature"]
    if len(X) < MIN_HEURES:
        raise SystemExit(f"Seulement {len(X)} heures alignees mesures/API : il en faut "
                         f"{MIN_HEURES} (3 jours de collecte). Relancer plus tard.")

    # Decoupage chronologique 70 / 30
    i = int(0.7 * len(X))
    Xa, Xt, ya, yt = X.iloc[:i], X.iloc[i:], ecart.iloc[:i], ecart.iloc[i:]
    reel_t = api.iloc[i:] + yt
    normaliseur = StandardScaler().fit(Xa)
    Xa_n, Xt_n = normaliseur.transform(Xa), normaliseur.transform(Xt)

    resultats = {
        "api_brute": mae(reel_t, api.iloc[i:]),
        "ecart_moyen_constant": mae(reel_t, api.iloc[i:] + ya.mean()),
    }
    candidats = {
        "ridge": Ridge(alpha=1.0),
        "gradient_boost": GradientBoostingRegressor(n_estimators=150, max_depth=3,
                                                    learning_rate=0.05, random_state=42),
    }
    for nom, modele in candidats.items():
        modele.fit(Xa_n, ya)
        resultats[nom] = mae(reel_t, api.iloc[i:] + modele.predict(Xt_n))

    print(f"\n===== MAE de la temperature sur le test ({len(Xt)} heures) =====")
    for nom, v in resultats.items():
        print(f"{nom:<22}{v:>7.3f} degC")
    meilleur = min(candidats, key=lambda n: resultats[n])
    gain = round(100 * (1 - resultats[meilleur] / resultats["api_brute"]), 1)
    print(f"Modele retenu : {meilleur} (gain de {gain} % par rapport a l'API brute)")

    # Le modele final est reentraine sur toutes les heures disponibles
    normaliseur = StandardScaler().fit(X)
    modele = candidats[meilleur].fit(normaliseur.transform(X), ecart)

    rapport = {
        "version": VERSION, "modele": meilleur,
        "date_entrainement": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "heures": len(X), "heures_test": len(Xt),
        "ecart_moyen_degC": round(float(ecart.mean()), 2),
        "mae_test_degC": resultats, "gain_vs_api_pct": gain,
    }
    paquet = {"version": VERSION, "nom": meilleur, "modele": modele,
              "normaliseur": normaliseur, "colonnes": COLONNES,
              "date_entrainement": rapport["date_entrainement"]}
    with open(P.MODELE_BIAIS, "wb") as f:
        pickle.dump(paquet, f)
    P.METRIQUES_BIAIS.write_text(json.dumps(rapport, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Modele sauvegarde : {P.MODELE_BIAIS}")
    return paquet


if __name__ == "__main__":
    entrainer()
