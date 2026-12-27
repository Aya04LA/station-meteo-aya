# ==================================================
# B6 : CLASSIFICATION PLUIE / PAS DE PLUIE DANS LES 3 PROCHAINES HEURES
# Entree : tendance de pression (dP 1 h, 3 h, 6 h), pression, humidite et sa variation,
#          ecart au point de rosee (T - Td), heure ; toutes mesurables par la station
# Cible  : au moins 0,2 mm de pluie entre t+1 h et t+3 h
#
#  1. pre-entrainement sur l'historique Open-Meteo (>= 2 ans, horaire)
#  2. regression logistique (reference) puis random forest, classes ponderees
#     (la pluie est rare) ; choix du modele et du seuil de decision par
#     validation croisee temporelle (TimeSeriesSplit, 4 plis)
#  3. evaluation : matrice de confusion, precision, rappel, F1
#  4. sauvegarde : modele_pluie.pkl (modele + normaliseur)
# Entraine sur le Raspberry Pi 5 (Edge AI).
#
# Utilisation :
#   python3 telecharger_historique.py
#   python3 entrainer_pluie.py
#   python3 entrainer_pluie.py --local    # + evaluation sur les mesures de la station
# ==================================================

import argparse
import json
import pickle
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (confusion_matrix, f1_score, precision_score, recall_score,
                             roc_auc_score)
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "serveur"))
import parametres as P  # noqa: E402

VERSION = "v1"
SEUIL_PLUIE_MM = 0.2
COLONNES = ["dP_1h", "dP_3h", "dP_6h", "Pression", "Humidite", "dHR_3h",
            "Ecart_rosee", "heure_sin", "heure_cos"]
SEUILS = np.round(np.arange(0.20, 0.81, 0.05), 2)


def point_de_rosee(t, hr):
    """Formule de Magnus (degC)."""
    a, b = 17.62, 243.12
    gamma = np.log(np.clip(hr, 1, 100) / 100) + a * t / (b + t)
    return b * gamma / (a - gamma)


def caracteristiques(df):
    """Variables d'entree a partir d'une serie horaire (Temperature, Humidite, Pression)."""
    X = pd.DataFrame(index=df.index)
    X["dP_1h"] = df["Pression"] - df["Pression"].shift(1)
    X["dP_3h"] = df["Pression"] - df["Pression"].shift(3)
    X["dP_6h"] = df["Pression"] - df["Pression"].shift(6)
    X["Pression"] = df["Pression"]
    X["Humidite"] = df["Humidite"]
    X["dHR_3h"] = df["Humidite"] - df["Humidite"].shift(3)
    X["Ecart_rosee"] = df["Temperature"] - point_de_rosee(df["Temperature"], df["Humidite"])
    X["heure_sin"] = np.sin(2 * np.pi * df.index.hour / 24)
    X["heure_cos"] = np.cos(2 * np.pi * df.index.hour / 24)
    return X[COLONNES]


def cible_historique(df):
    """1 s'il tombe au moins 0,2 mm entre t+1 h et t+3 h."""
    futur = sum(df["Precipitation"].shift(-h) for h in (1, 2, 3))
    y = (futur >= SEUIL_PLUIE_MM).astype(float)
    y[futur.isna()] = np.nan
    return y


def cible_locale(df):
    """Sur les mesures de la station : 1 si le capteur detecte la pluie entre t+1 et t+3 h."""
    futur = pd.concat([df["Pluie"].shift(-h) for h in (1, 2, 3)], axis=1)
    y = futur.max(axis=1)
    y[futur.isna().all(axis=1)] = np.nan
    return y


def evaluer(y_vrai, y_predit, proba=None):
    tn, fp, fn, tp = confusion_matrix(y_vrai, y_predit, labels=[0, 1]).ravel()
    resultat = {
        "matrice_confusion": {"VN": int(tn), "FP": int(fp), "FN": int(fn), "VP": int(tp)},
        "precision": round(float(precision_score(y_vrai, y_predit, zero_division=0)), 3),
        "rappel": round(float(recall_score(y_vrai, y_predit, zero_division=0)), 3),
        "F1": round(float(f1_score(y_vrai, y_predit, zero_division=0)), 3),
        "exactitude": round(float(np.mean(y_vrai == y_predit)), 3),
    }
    if proba is not None and len(set(y_vrai)) == 2:
        resultat["AUC"] = round(float(roc_auc_score(y_vrai, proba)), 3)
    return resultat


def afficher(titre, resultats):
    print(f"\n===== {titre} =====")
    print(f"{'modele':<22}{'precision':>10}{'rappel':>8}{'F1':>7}{'AUC':>7}   matrice (VN FP / FN VP)")
    for nom, r in resultats.items():
        m = r["matrice_confusion"]
        auc = f"{r['AUC']:>7.3f}" if "AUC" in r else f"{'-':>7}"
        print(f"{nom:<22}{r['precision']:>10.3f}{r['rappel']:>8.3f}{r['F1']:>7.3f}{auc}   "
              f"{m['VN']} {m['FP']} / {m['FN']} {m['VP']}")


def entrainer(evaluer_local=False):
    P.creer_dossiers()
    historique = pd.read_csv(P.CSV_HISTORIQUE)
    historique["Date_Heure"] = pd.to_datetime(historique["Date_Heure"], utc=True)
    historique = historique.set_index("Date_Heure").sort_index()

    X = caracteristiques(historique)
    y = cible_historique(historique)
    valide = X.notna().all(axis=1) & y.notna()
    X, y = X[valide], y[valide].astype(int)
    print(f"{len(X)} heures, pluie dans les 3 h suivantes : {100 * y.mean():.1f} % des cas")

    # Decoupage chronologique : 85 % pour apprendre et choisir, 15 % (le plus recent) pour le test
    i_test = int(0.85 * len(X))
    Xa, Xt, ya, yt = X.iloc[:i_test], X.iloc[i_test:], y.iloc[:i_test], y.iloc[i_test:]

    candidats = {
        "regression_logistique": lambda: make_pipeline(
            StandardScaler(), LogisticRegression(class_weight="balanced", max_iter=1000)),
        "random_forest": lambda: make_pipeline(
            StandardScaler(), RandomForestClassifier(n_estimators=200, min_samples_leaf=20,
                                                     class_weight="balanced_subsample",
                                                     n_jobs=-1, random_state=42)),
    }

    # Validation croisee temporelle : chaque pli apprend sur le passe et predit la suite
    validation, seuils = {}, {}
    for nom, fabrique in candidats.items():
        vrais, probas = [], []
        for i_app, i_val in TimeSeriesSplit(n_splits=4).split(Xa):
            pipeline = fabrique().fit(Xa.iloc[i_app], ya.iloc[i_app])
            probas.append(pipeline.predict_proba(Xa.iloc[i_val])[:, 1])
            vrais.append(ya.iloc[i_val].to_numpy())
        vrais, probas = np.concatenate(vrais), np.concatenate(probas)
        f1 = {s_: f1_score(vrais, (probas >= s_).astype(int), zero_division=0) for s_ in SEUILS}
        seuils[nom] = float(max(f1, key=f1.get))
        validation[nom] = evaluer(vrais, (probas >= seuils[nom]).astype(int), probas)
        validation[nom]["seuil"] = seuils[nom]
    afficher("VALIDATION CROISEE TEMPORELLE (seuil optimise sur F1)", validation)

    meilleur = max(candidats, key=lambda nom: validation[nom]["F1"])
    seuil = seuils[meilleur]
    pipeline = candidats[meilleur]().fit(Xa, ya)
    normaliseur, modele = pipeline[0], pipeline[-1]
    proba_test = pipeline.predict_proba(Xt)[:, 1]
    test = {
        "toujours_sec": evaluer(yt.to_numpy(), np.zeros(len(yt), dtype=int)),
        "tendance_baisse_1hPa": evaluer(yt.to_numpy(), (Xt["dP_3h"] <= -1.0).astype(int).to_numpy()),
        meilleur: evaluer(yt.to_numpy(), (proba_test >= seuil).astype(int), proba_test),
    }
    afficher(f"TEST {Xt.index[0]:%Y-%m-%d} -> {Xt.index[-1]:%Y-%m-%d}, modele {meilleur}, "
             f"seuil {seuil}", test)

    importance = None
    if hasattr(modele, "feature_importances_"):
        importance = dict(zip(COLONNES, np.round(modele.feature_importances_, 3).tolist()))
    elif hasattr(modele, "coef_"):
        importance = dict(zip(COLONNES, np.round(modele.coef_[0], 3).tolist()))
    print("Importance des variables :", importance)

    rapport = {
        "version": VERSION,
        "modele": meilleur,
        "date_entrainement": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "proportion_pluie": round(float(y.mean()), 3),
        "seuil": seuil,
        "taille": {"apprentissage": len(Xa), "test": len(Xt)},
        "validation": validation,
        "test": test,
        "importance": importance,
    }

    if evaluer_local and P.CSV_HORAIRES.exists():
        locales = pd.read_csv(P.CSV_HORAIRES, index_col="Date_Heure", parse_dates=True)
        Xl, yl = caracteristiques(locales), cible_locale(locales)
        ok = Xl.notna().all(axis=1) & yl.notna()
        if ok.sum() >= 24:
            proba_l = modele.predict_proba(normaliseur.transform(Xl[ok]))[:, 1]
            rapport["local"] = evaluer(yl[ok].astype(int).to_numpy(),
                                       (proba_l >= seuil).astype(int), proba_l)
            afficher(f"MESURES LOCALES ({int(ok.sum())} heures)", {meilleur: rapport["local"]})
        else:
            print("Pas assez d'heures locales completes pour l'evaluation (24 au minimum)")

    paquet = {"version": VERSION, "nom": meilleur, "modele": modele,
              "normaliseur": normaliseur, "colonnes": COLONNES, "seuil": seuil,
              "date_entrainement": rapport["date_entrainement"]}
    with open(P.MODELE_PLUIE, "wb") as f:
        pickle.dump(paquet, f)
    P.METRIQUES_PLUIE.write_text(json.dumps(rapport, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nModele sauvegarde : {P.MODELE_PLUIE}\nMetriques : {P.METRIQUES_PLUIE}")
    return paquet


if __name__ == "__main__":
    analyse = argparse.ArgumentParser(description="Classification pluie / pas de pluie")
    analyse.add_argument("--local", action="store_true")
    entrainer(analyse.parse_args().local)
