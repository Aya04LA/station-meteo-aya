# ==================================================
# B6 : TELECHARGEMENT DE L'HISTORIQUE OPEN-METEO (lecture seule)
# Historique horaire (>= 2 ans) pour la position du site : temperature,
# humidite, pression au niveau de la mer, precipitations, nuages, vent.
# Une seule requete ; le fichier est reutilise (cache) s'il a moins de 24 h.
# Meme fichier que celui de Kaoutar (ia-prevision) : un seul telechargement suffit.
#
# Utilisation (sur le Raspberry Pi 5) :
#   python3 telecharger_historique.py            # 2 ans
#   python3 telecharger_historique.py --annees 3
#   python3 telecharger_historique.py --debut 2024-12-24 --fin 2026-12-24   # periode du rapport
# ==================================================

import argparse
import csv
import io
import time
from datetime import date, timedelta

import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "serveur"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "donnees"))
import parametres as P  # noqa: E402
from lecture import ecrire_atomique  # noqa: E402

URL_ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
VARIABLES = {
    "temperature_2m": "Temperature",
    "relative_humidity_2m": "Humidite",
    "pressure_msl": "Pression",
    "precipitation": "Precipitation",
    "cloud_cover": "Nuages",
    "wind_speed_10m": "Vent",
}


def telecharger(annees=2, forcer=False, debut=None, fin=None):
    P.creer_dossiers()
    fichier = P.CSV_HISTORIQUE

    # Cache : pas de nouvelle requete si le fichier est recent
    periode_fixe = debut is not None or fin is not None
    if not forcer and not periode_fixe and fichier.exists() and time.time() - fichier.stat().st_mtime < 24 * 3600:
        print("Historique deja present (moins de 24 h) :", fichier)
        return fichier

    fin = fin or date.today() - timedelta(days=2)        # l'archive a environ 2 jours de retard
    debut = debut or fin - timedelta(days=365 * annees)
    if debut >= fin:
        raise SystemExit("--debut doit etre avant --fin")
    parametres_requete = {
        "latitude": P.SITE_LAT,
        "longitude": P.SITE_LON,
        "start_date": debut.isoformat(),
        "end_date": fin.isoformat(),
        "hourly": ",".join(VARIABLES),
        "timezone": "UTC",
    }
    print(f"Requete Open-Meteo : {debut} -> {fin} ({P.SITE_LAT}, {P.SITE_LON})")

    # Nouvelle tentative avec delai croissant en cas d'erreur reseau ou de quota
    for essai in range(4):
        try:
            reponse = requests.get(URL_ARCHIVE, params=parametres_requete, timeout=60)
            if reponse.status_code == 200 and reponse.json().get("hourly", {}).get("time"):
                break
            print("Reponse HTTP", reponse.status_code, ":", reponse.text[:200])
            if reponse.status_code == 400 or reponse.status_code == 429 and "Daily" in reponse.text:   # periode invalide, quota du jour epuise
                raise SystemExit("Requete refusee : inutile de reessayer maintenant")
        except (requests.RequestException, ValueError) as erreur:
            print("Erreur reseau :", erreur)
        if essai < 3:
            time.sleep(10 * 2 ** essai)
    else:
        raise SystemExit("Echec du telechargement de l'historique")

    horaire = reponse.json()["hourly"]
    tampon = io.StringIO()
    writer = csv.writer(tampon, lineterminator="\n")
    writer.writerow(["Date_Heure"] + list(VARIABLES.values()))
    for i, heure in enumerate(horaire["time"]):
        writer.writerow([heure + ":00Z"] + [horaire[v][i] for v in VARIABLES])
    ecrire_atomique(fichier, tampon.getvalue())
    print(f"{len(horaire['time'])} heures enregistrees dans {fichier}")
    return fichier


if __name__ == "__main__":
    analyse = argparse.ArgumentParser(description=__doc__)
    analyse.add_argument("--annees", type=int, default=2)
    analyse.add_argument("--forcer", action="store_true", help="ignorer le cache")
    analyse.add_argument("--debut", type=date.fromisoformat, help="AAAA-MM-JJ")
    analyse.add_argument("--fin", type=date.fromisoformat, help="AAAA-MM-JJ")
    arguments = analyse.parse_args()
    telecharger(arguments.annees, arguments.forcer, arguments.debut, arguments.fin)
