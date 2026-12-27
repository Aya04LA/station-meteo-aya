# ==================================================
# B4 : CLIENT OPEN-METEO (API publique, LECTURE SEULE)
#  - prevision horaire : temperature, humidite, pression, precipitations,
#    nuages, vent, rayonnement, pour la position du site
#  - 2 sources (extension) : modele "best_match" et modele ECMWF
#  - limitation du debit : AU PLUS 1 requete toutes les 15 min (cache local)
#  - nouvelle tentative avec delai croissant en cas d'erreur
#  - aucune cle ni secret : l'API est publique
#
# Utilisation :
#   python3 open_meteo.py              # service : une requete toutes les 15 min
#   python3 open_meteo.py --une-fois   # une requete (ou le cache s'il est recent)
# ==================================================

import argparse
import csv
import json
import time
from datetime import datetime, timedelta, timezone

import requests

import parametres as P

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
        return json.loads(P.CACHE_API.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def age_cache_min(cache):
    if not cache:
        return float("inf")
    return (time.time() - cache["horodatage"]) / 60


def interroger_api():
    """Une requete GET (lecture seule) avec nouvelles tentatives espacees."""
    parametres = {
        "latitude": P.SITE_LAT,
        "longitude": P.SITE_LON,
        "hourly": ",".join(VARIABLES),
        "models": ",".join(P.OPEN_METEO_MODELES),
        "past_days": 1,
        "forecast_days": 2,
        "timezone": "UTC",
    }
    delai = 30
    for essai in range(4):
        try:
            reponse = requests.get(URL, params=parametres, timeout=30)
            if reponse.status_code == 200:
                return reponse.json()
            print(f"Open-Meteo HTTP {reponse.status_code} : {reponse.text[:150]}")
            if reponse.status_code == 400:      # requete invalide : inutile de reessayer
                return None
        except requests.RequestException as erreur:
            print("Erreur reseau :", erreur)
        time.sleep(delai)
        delai *= 2                               # 30 s, 60 s, 120 s, 240 s
    return None


def obtenir_prevision(forcer=False):
    """Renvoie la derniere reponse de l'API ; nouvelle requete seulement si le cache a
    plus de OPEN_METEO_PERIODE_MIN minutes (jamais moins de 15 min)."""
    P.creer_dossiers()
    cache = lire_cache()
    if cache and age_cache_min(cache) < P.OPEN_METEO_PERIODE_MIN and not forcer:
        return cache, False
    donnees = interroger_api()
    if donnees is None:
        return cache, False                      # on garde l'ancienne prevision
    cache = {"horodatage": time.time(), "donnees": donnees}
    P.CACHE_API.write_text(json.dumps(cache), encoding="utf-8")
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
                valeurs.append(serie[i] if serie is not None else None)
            lignes.append([heure + ":00Z", modele] + valeurs)
    return lignes


def enregistrer(cache):
    """Ajoute dans api_open_meteo.csv les heures de -1 h a +3 h autour de la requete.
    Ce sont les valeurs comparees aux mesures (correction de biais)."""
    date_requete = datetime.fromtimestamp(cache["horodatage"], timezone.utc)
    debut = (date_requete - timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
    fin = date_requete + timedelta(hours=3)
    nouveau = not P.CSV_API.exists()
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
        if arguments.une_fois:
            for ligne in prevision_prochaines_heures():
                print(ligne)
            return
        time.sleep(P.OPEN_METEO_PERIODE_MIN * 60)


if __name__ == "__main__":
    main()
