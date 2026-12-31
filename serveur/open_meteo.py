# ==================================================
# B4 : CLIENT OPEN-METEO (API publique, LECTURE SEULE)
#  - prevision horaire : temperature, humidite, pression, precipitations,
#    nuages, vent, rayonnement, pour la position du site
#  - 2 sources (extension) : modele "best_match" et modele ECMWF
#  - limitation du debit : AU PLUS 1 requete toutes les 15 min (cache local)
#  - panne de reseau : nouvel essai apres 30 s puis 60 s ; refus du serveur (429, 5xx) :
#    on attend le creneau suivant, de plus en plus loin (15, 30, 60, 120 min)
#  - aucune cle ni secret : l'API est publique
#
# Utilisation :
#   python3 open_meteo.py              # service : une requete toutes les 15 min
#   python3 open_meteo.py --une-fois   # une requete (ou le cache s'il est recent)
# ==================================================

import argparse
import csv
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

import parametres as P

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "donnees"))
from lecture import ecrire_atomique, retirer_ligne_incomplete  # noqa: E402

URL = "https://api.open-meteo.com/v1/forecast"
VARIABLES = {
    "temperature_2m": "Temperature",
    "relative_humidity_2m": "Humidite",
    "pressure_msl": "Pression",
    "precipitation": "Precipitation",
    "precipitation_probability": "Proba_precip",
    "cloud_cover": "Nuages",
    "wind_speed_10m": "Vent",
    "shortwave_radiation": "Rayonnement",
}
ENTETE = ["Date_Requete", "Date_Heure", "Modele"] + list(VARIABLES.values())


def lire_cache():
    if not P.CACHE_API.exists():
        return None
    try:
        cache = json.loads(P.CACHE_API.read_text(encoding="utf-8"))
        return cache if cache["horodatage"] and reponse_valide(cache["donnees"]) else None
    except (ValueError, KeyError, TypeError):
        return None


def reponse_valide(donnees):
    """HTTP 200 ne suffit pas : il faut les heures demandees."""
    return isinstance(donnees, dict) and isinstance(donnees.get("hourly"), dict) \
        and bool(donnees["hourly"].get("time"))


def lire_essai():
    """Dernier appel arrive jusqu'au serveur : {"horodatage", "echecs"}. Garde sur disque, pour que
    la limite de 1 requete par 15 min tienne aussi quand le service redemarre."""
    try:
        essai = json.loads(P.ESSAI_API.read_text(encoding="utf-8"))
        return {"horodatage": float(essai["horodatage"]), "echecs": int(essai["echecs"])}
    except (OSError, ValueError, KeyError, TypeError):
        return {"horodatage": 0.0, "echecs": 0}


def attente_min():
    """Minutes a attendre avant d'avoir le droit de faire une nouvelle requete."""
    essai = lire_essai()
    delai = P.OPEN_METEO_PERIODE_MIN * 2 ** min(essai["echecs"], 3)
    ecoule = (time.time() - essai["horodatage"]) / 60
    return 0.0 if ecoule < 0 else max(0.0, delai - ecoule)      # ecoule < 0 : l'horloge du Pi a recule


def age_cache_min(cache):
    if not cache:
        return float("inf")
    return (time.time() - cache["horodatage"]) / 60


def interroger_api():
    """Une requete GET (lecture seule). On ne reessaie tout de suite que si le serveur n'a pas ete joint."""
    parametres = {
        "latitude": P.SITE_LAT,
        "longitude": P.SITE_LON,
        "hourly": ",".join(VARIABLES),
        "models": ",".join(P.OPEN_METEO_MODELES),
        "past_days": 1,
        "forecast_days": 2,
        "timezone": "UTC",
    }
    echecs = lire_essai()["echecs"]

    def noter(n):
        ecrire_atomique(P.ESSAI_API, json.dumps({"horodatage": time.time(), "echecs": n}))

    for pause in (30, 60, None):
        try:
            reponse = requests.get(URL, params=parametres, timeout=30)
        except requests.ConnectionError as erreur:
            print("Open-Meteo injoignable :", str(erreur)[:150])
            if pause:
                time.sleep(pause)
            continue
        except requests.RequestException as erreur:
            print("Erreur Open-Meteo :", str(erreur)[:150])
            noter(echecs + 1)
            return None
        try:
            donnees = reponse.json() if reponse.status_code == 200 else None
        except ValueError:
            donnees = None
        if reponse_valide(donnees):
            noter(0)
            return donnees
        noter(echecs + 1)
        print(f"Open-Meteo HTTP {reponse.status_code}, reponse inutilisable : {reponse.text[:150]}")
        return None
    return None


def obtenir_prevision():
    """Renvoie la derniere reponse de l'API ; nouvelle requete seulement si le cache a
    plus de OPEN_METEO_PERIODE_MIN minutes (jamais moins de 15 min)."""
    P.creer_dossiers()
    cache = lire_cache()
    if cache and age_cache_min(cache) < P.OPEN_METEO_PERIODE_MIN:
        return cache, False
    if attente_min() > 0:
        return cache, False
    donnees = interroger_api()
    if donnees is None:
        return cache, False                      # on garde l'ancienne prevision
    cache = {"horodatage": time.time(), "donnees": donnees}
    ecrire_atomique(P.CACHE_API, json.dumps(cache))
    return cache, True


def lignes_par_modele(donnees):
    """Transforme la reponse JSON en lignes (une par heure et par modele)."""
    horaire = donnees["hourly"]
    lignes = []
    for modele in P.OPEN_METEO_MODELES:
        for i, heure in enumerate(horaire["time"]):
            valeurs = []
            for v in VARIABLES:
                # Avec plusieurs modeles, l'API suffixe les variables : temperature_2m_ecmwf_ifs025
                serie = horaire.get(f"{v}_{modele}")
                if serie is None and len(P.OPEN_METEO_MODELES) == 1:
                    serie = horaire.get(v)
                valeurs.append(serie[i] if serie is not None and i < len(serie) else None)
            if all(v is None for v in valeurs):
                continue
            lignes.append([heure + ":00Z", modele] + valeurs)
    return lignes


def enregistrer(cache):
    """Ajoute dans api_open_meteo.csv les heures de -1 h a +3 h autour de la requete.
    Ce sont les valeurs comparees aux mesures (correction de biais)."""
    date_requete = datetime.fromtimestamp(cache["horodatage"], timezone.utc)
    debut = (date_requete - timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
    fin = date_requete + timedelta(hours=3)
    retirer_ligne_incomplete(P.CSV_API)
    nouveau = not P.CSV_API.exists() or P.CSV_API.stat().st_size == 0
    n = 0
    with open(P.CSV_API, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if nouveau:
            writer.writerow(ENTETE)
        for ligne in lignes_par_modele(cache["donnees"]):
            heure = datetime.fromisoformat(ligne[0].replace("Z", "+00:00"))
            if debut <= heure <= fin:
                writer.writerow([date_requete.strftime("%Y-%m-%dT%H:%M:%SZ")] +
                                ["" if v is None else v for v in ligne])
                n += 1
    return n


def prevision_prochaines_heures(heures=3, modele=None):
    """Pour les autres scripts : prevision de l'API (cache) de l'heure actuelle a +heures.
    Renvoie une liste de dictionnaires, sans faire de requete."""
    cache = lire_cache()
    if not cache:
        return []
    modele = modele or P.OPEN_METEO_MODELES[0]
    maintenant = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    resultat = []
    for ligne in lignes_par_modele(cache["donnees"]):
        if ligne[1] != modele:
            continue
        heure = datetime.fromisoformat(ligne[0].replace("Z", "+00:00"))
        if maintenant <= heure <= maintenant + timedelta(hours=heures):
            resultat.append(dict(zip(ENTETE[1:], ligne)))
    return resultat


def main():
    analyse = argparse.ArgumentParser(description="Client Open-Meteo en lecture seule")
    analyse.add_argument("--une-fois", action="store_true")
    arguments = analyse.parse_args()
    while True:
        cache, nouvelle = obtenir_prevision()
        if nouvelle:
            n = enregistrer(cache)
            print(f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC : requete OK, {n} lignes ajoutees")
        elif cache:
            print(f"Cache utilise (age {age_cache_min(cache):.0f} min) : pas de requete")
        else:
            print("Pas encore de prevision Open-Meteo")
        if arguments.une_fois:
            for ligne in prevision_prochaines_heures():
                print(ligne)
            return
        time.sleep(60 * max(1.0, attente_min()))


if __name__ == "__main__":
    main()
