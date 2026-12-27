# ==================================================
# B5 : NETTOYAGE ET ALIGNEMENT DES DONNEES (pandas, Raspberry Pi 5)
#  1. nettoyage des mesures : doublons, valeurs hors bornes, sauts brusques
#  2. reechantillonnage horaire (UTC)
#  3. alignement mesures <-> API Open-Meteo (jointure sur l'heure UTC)
#  4. tendance de pression dp sur 1 h et 3 h + classe (hausse / stable / baisse)
# Sortie : ~/meteo/donnees/donnees_horaires.csv
#
# Utilisation : python3 nettoyage.py
# ==================================================

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "serveur"))
import parametres as P  # noqa: E402

SAUT_MAX_TEMP = 5.0            # degC en 5 min
PRESSION_MIN, PRESSION_MAX = 950.0, 1050.0
SEUIL_TENDANCE_3H = 1.0        # hPa en 3 h (classes simplifiees de la tendance barometrique)


def charger_mesures(chemin=P.CSV_MESURES):
    df = pd.read_csv(chemin)
    df["Date_Heure"] = pd.to_datetime(df["Date_Heure"], utc=True)
    return df.sort_values("Date_Heure")


def nettoyer(df):
    """Renvoie (mesures nettoyees, rapport du nettoyage)."""
    rapport = {"lignes_brutes": len(df)}
    df = df.drop_duplicates(subset=["Date_Heure", "seq"]).copy()
    rapport["doublons"] = rapport["lignes_brutes"] - len(df)

    numeriques = ["Temperature", "Humidite", "Pression", "Temp_BMP", "Luminosite", "Batterie"]
    df[numeriques] = df[numeriques].apply(pd.to_numeric, errors="coerce")

    # Valeurs hors bornes physiques
    hors = (df["Pression"] < PRESSION_MIN) | (df["Pression"] > PRESSION_MAX)
    rapport["pression_hors_bornes"] = int(hors.sum())
    df.loc[hors, "Pression"] = np.nan
    hors = (df["Humidite"] < 0) | (df["Humidite"] > 100)
    rapport["humidite_hors_bornes"] = int(hors.sum())
    df.loc[hors, "Humidite"] = np.nan

    # Sauts brusques de temperature : > 5 degC entre deux mesures espacees de <= 10 min,
    # dans les deux sens (pic isole = mesure fausse)
    t = df["Temperature"]
    dt = df["Date_Heure"].diff().dt.total_seconds() / 60
    saut_avant = (t.diff().abs() > SAUT_MAX_TEMP) & (dt <= 10)
    saut_apres = (t.diff(-1).abs() > SAUT_MAX_TEMP) & (dt.shift(-1) <= 10)
    pics = saut_avant & saut_apres
    rapport["pics_temperature"] = int(pics.sum())
    df.loc[pics, "Temperature"] = np.nan
    return df.set_index("Date_Heure"), rapport


def horaire(df):
    """Moyennes horaires ; pluie = 1 si au moins une mesure de l'heure etait mouillee."""
    h = df[["Temperature", "Humidite", "Pression", "Luminosite", "Batterie"]].resample("1h").mean()
    h["Pluie"] = df["Pluie"].resample("1h").max()
    h["Nb_mesures"] = df["seq"].resample("1h").count()
    trous = h["Nb_mesures"] == 0
    h.loc[trous, "Pluie"] = np.nan
    # Les trous courts (<= 2 h) sont interpoles pour T, HR et P
    h[["Temperature", "Humidite", "Pression"]] = h[["Temperature", "Humidite", "Pression"]] \
        .interpolate(method="time", limit=2, limit_area="inside")
    return h


def charger_api(chemin=P.CSV_API):
    """Pour chaque heure et chaque modele, garde la prevision la plus recente faite
    au plus 30 min apres le debut de l'heure (prevision a tres court terme)."""
    if not Path(chemin).exists():
        return None
    api = pd.read_csv(chemin)
    api["Date_Requete"] = pd.to_datetime(api["Date_Requete"], utc=True)
    api["Date_Heure"] = pd.to_datetime(api["Date_Heure"], utc=True)
    api = api[api["Date_Requete"] <= api["Date_Heure"] + pd.Timedelta(minutes=30)]
    api = api.sort_values("Date_Requete").groupby(["Date_Heure", "Modele"]).last().reset_index()
    tableaux = []
    for i, modele in enumerate(P.OPEN_METEO_MODELES):
        prefixe = "API_" if i == 0 else f"API{i + 1}_"
        partie = api[api["Modele"] == modele].set_index("Date_Heure")
        partie = partie.drop(columns=["Modele", "Date_Requete"]).add_prefix(prefixe)
        tableaux.append(partie)
    return pd.concat(tableaux, axis=1)


def tendance_pression(df, colonne="Pression"):
    """Ajoute dP_1h, dP_3h (hPa) et la classe de tendance."""
    df["dP_1h"] = df[colonne] - df[colonne].shift(1)
    df["dP_3h"] = df[colonne] - df[colonne].shift(3)
    df["Tendance"] = np.select(
        [df["dP_3h"] <= -SEUIL_TENDANCE_3H, df["dP_3h"] >= SEUIL_TENDANCE_3H],
        ["baisse", "hausse"], default="stable")
    df.loc[df["dP_3h"].isna(), "Tendance"] = ""
    return df


def preparer():
    P.creer_dossiers()
    mesures, rapport = nettoyer(charger_mesures())
    donnees = horaire(mesures)
    api = charger_api()
    if api is not None:
        donnees = donnees.join(api, how="left")          # jointure sur l'heure UTC
    donnees = tendance_pression(donnees)
    donnees.index.name = "Date_Heure"
    donnees.to_csv(P.CSV_HORAIRES, date_format="%Y-%m-%dT%H:%M:%SZ")
    rapport["heures"] = len(donnees)
    rapport["heures_avec_api"] = int(donnees["API_Temperature"].notna().sum()) if api is not None else 0
    return donnees, rapport


if __name__ == "__main__":
    donnees, rapport = preparer()
    print("Rapport du nettoyage :", rapport)
    print(f"Fichier : {P.CSV_HORAIRES}")
    print(donnees.tail())
