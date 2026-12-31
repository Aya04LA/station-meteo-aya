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
sys.path.insert(0, str(Path(__file__).resolve().parent))
import parametres as P  # noqa: E402
from lecture import lire_csv  # noqa: E402

SAUT_MAX_TEMP = 5.0            # degC en 5 min
PRESSION_MIN, PRESSION_MAX = 950.0, 1050.0
TROU_MAX_H = 2                 # trou le plus long que l'on interpole
SEUIL_TENDANCE_3H = 1.0        # hPa en 3 h (classes simplifiees de la tendance barometrique)


def charger_mesures(chemin=None):
    chemin = chemin or P.CSV_MESURES
    df = lire_csv(chemin)
    if df is None:
        raise SystemExit(f"Aucune mesure lisible dans {chemin}")
    return df.sort_values("Date_Heure")


def nettoyer(df):
    """Renvoie (mesures nettoyees, rapport du nettoyage)."""
    rapport = {"lignes_brutes": len(df)}
    df = df.drop_duplicates(subset=["Date_Heure", "seq"]).copy()
    rapport["doublons"] = rapport["lignes_brutes"] - len(df)

    numeriques = ["Temperature", "Humidite", "Pression", "Temp_BMP", "Luminosite", "Pluie", "Batterie"]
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


def combler_trous(h):
    """Interpole T, HR et P dans les trous de TROU_MAX_H heures au plus. Un trou plus long reste
    entierement vide (interpolate(limit=2) remplirait les 2 premieres heures d'une longue panne)."""
    for c in ("Temperature", "Humidite", "Pression"):
        vide = h[c].isna()
        longueur = vide.groupby((~vide).cumsum()).transform("sum")
        rempli = h[c].interpolate(method="time", limit_area="inside")
        h[c] = h[c].where(~vide | (longueur > TROU_MAX_H), rempli)
    return h


def horaire(df):
    """Une ligne par heure UTC ronde, comme l'API : a 14:00, elle donne la valeur de 14:00.
    T, HR, P : moyenne de 13:30 a 14:30. Une moyenne de 14:00 a 15:00 aurait une demi-heure de
    retard sur l'API, et la correction de biais apprendrait ce decalage au lieu du vrai ecart.
    Pluie : 1 si une mesure de l'heure ecoulee (13:00 a 14:00) etait mouillee, comme les
    precipitations d'Open-Meteo (somme de l'heure precedente)."""
    centre = df.copy()
    centre.index = (df.index + pd.Timedelta(minutes=30)).floor("1h")
    colonnes = ["Temperature", "Humidite", "Pression", "Luminosite", "Batterie"]
    h = centre[colonnes].resample("1h").mean()
    h["Nb_mesures"] = centre["seq"].resample("1h").count()
    h["Pluie"] = df["Pluie"].resample("1h", closed="right", label="right").max().reindex(h.index)
    return combler_trous(h)


def grille_glissante(df, heures=12, fenetre_min=20):
    """Pour l'inference : valeurs a T, T-1 h, T-2 h... ou T est la derniere mesure. Chaque valeur est
    la moyenne des fenetre_min minutes qui la precedent, donc les differences (dP 1 h, 3 h, 6 h)
    portent sur des heures entieres, comme pendant l'apprentissage."""
    fin = df.index.max()
    instants = [fin - pd.Timedelta(hours=k) for k in range(heures, -1, -1)]
    colonnes = ["Temperature", "Humidite", "Pression"]
    lignes = []
    for t in instants:
        partie = df.loc[(df.index > t - pd.Timedelta(minutes=fenetre_min)) & (df.index <= t), colonnes]
        lignes.append(partie.mean())
    return combler_trous(pd.DataFrame(lignes, index=pd.DatetimeIndex(instants), columns=colonnes).astype(float))


def charger_api(chemin=None):
    """Pour chaque heure et chaque modele, garde la prevision la plus recente faite
    au plus 30 min apres le debut de l'heure (prevision a tres court terme)."""
    api = lire_csv(chemin or P.CSV_API, ("Date_Requete", "Date_Heure"))
    if api is None:
        return None
    api = api[api["Date_Requete"] <= api["Date_Heure"] + pd.Timedelta(minutes=30)]
    api = api.sort_values("Date_Requete").drop_duplicates(["Date_Heure", "Modele"], keep="last")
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
