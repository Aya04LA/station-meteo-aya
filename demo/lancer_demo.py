"""Demonstration sans materiel : fabrique des donnees SIMULEES, lance la vraie chaine
(nettoyage, entrainement, inference) puis le tableau de bord.

    pip install -r requirements.txt
    python demo/lancer_demo.py              # puis ouvrir http://localhost:8501
    python demo/lancer_demo.py --sans-page  # calcule tout, sans ouvrir le tableau de bord

Rien n'est ecrit dans ~/meteo : tout va dans demo/donnees_demo/ (ignore par Git).
Aucune requete Internet, aucun broker MQTT.
"""

import argparse
import csv
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

RACINE = Path(__file__).resolve().parents[1]
DOSSIER = Path(__file__).resolve().parent / "donnees_demo"
os.environ["METEO_DIR"] = str(DOSSIER)          # avant l'import de parametres.py
os.environ.pop("CSV_MESURES", None)
for d in ("serveur", "donnees", "ia-classification"):
    sys.path.insert(0, str(RACINE / d))

import entrainer_biais  # noqa: E402
import entrainer_pluie  # noqa: E402
import inference_edge  # noqa: E402
import nettoyage  # noqa: E402
import open_meteo  # noqa: E402
import parametres as P  # noqa: E402

JOURS_HISTORIQUE, JOURS_MESURES = 400, 6
FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def temps_simule(debut, heures, graine):
    """Meteo horaire inventee mais coherente : des depressions passent, la pression baisse,
    l'humidite monte, puis il pleut parfois."""
    hasard = np.random.default_rng(graine)
    index = pd.date_range(debut, periods=heures, freq="h", tz="UTC")
    h = index.hour.to_numpy()
    creux = np.zeros(heures)
    t = 30.0
    while t < heures:
        force, largeur = hasard.uniform(4, 14), hasard.uniform(10, 26)
        creux += force * np.exp(-0.5 * ((np.arange(heures) - t) / largeur) ** 2)
        t += hasard.uniform(70, 220)
    derive = np.cumsum(hasard.normal(0, 0.12, heures))
    derive -= pd.Series(derive).rolling(120, min_periods=1).mean().to_numpy()
    pression = 1019 - creux + derive + 0.6 * np.sin(4 * np.pi * h / 24)
    nuages = np.clip(12 + 9 * creux + hasard.normal(0, 12, heures), 0, 100)
    soleil = np.clip(np.sin(np.pi * (h - 6) / 13), 0, None) * (1 - 0.7 * nuages / 100)
    temperature = 15 + 6 * soleil - 0.12 * creux + hasard.normal(0, 0.25, heures)
    humidite = np.clip(68 + 2.4 * creux - 22 * soleil + hasard.normal(0, 3, heures), 25, 100)
    risque = 1 / (1 + np.exp(-(0.55 * creux - 5.2)))
    pluie = np.where(hasard.random(heures) < risque, hasard.gamma(1.2, 0.9, heures), 0).round(1)
    return pd.DataFrame({"Temperature": temperature.round(1), "Humidite": humidite.round(0), "Pression": pression.round(1),
                         "Precipitation": pluie, "Nuages": nuages.round(0),
                         "Vent": np.clip(9 + creux + hasard.normal(0, 3, heures), 0, None).round(1),
                         "Rayonnement": (750 * soleil).round(0)}, index=index)


def une_mesure(reel, instant, seq, hasard):
    """Ce que l'ESP32 aurait publie a cet instant (la station est 1,2 degC plus chaude au soleil)."""
    x = (instant - reel.index[0]).total_seconds() / 3600
    v = {c: float(np.interp(x, np.arange(len(reel)), reel[c])) for c in reel}
    pleut = reel["Precipitation"].iloc[min(int(np.ceil(x)), len(reel) - 1)] > 0
    soleil = v["Rayonnement"] / 750
    return [instant.strftime(FORMAT), seq, round(v["Temperature"] + 1.4 * soleil - 0.5 + hasard.normal(0, 0.08), 1),
            round(min(100, v["Humidite"] + hasard.normal(0, 0.6)), 1), round(v["Pression"] + hasard.normal(0, 0.05), 1),
            round(v["Temperature"] + 1.4 * soleil + 0.1, 1), round(100 * soleil, 1),
            int(1300 + 200 * hasard.random()) if pleut else int(3600 + 100 * hasard.random()),
            int(pleut), round(4.05 - 0.1 * hasard.random(), 2), int(-62 - 6 * hasard.random())]


def fabriquer(graine=7, maintenant=None):
    """Ecrit l'historique, les mesures et les previsions de l'API. Renvoie le temps simule."""
    P.creer_dossiers()
    for ancien in list(P.DOSSIER_DONNEES.glob("*")) + list(P.DOSSIER_MODELES.glob("*")):
        ancien.unlink()
    P.MARQUE_DEMO.write_text("Donnees simulees par demo/lancer_demo.py\n", encoding="utf-8")
    hasard = np.random.default_rng(graine)
    maintenant = (maintenant or datetime.now(timezone.utc)).replace(microsecond=0)
    heure = maintenant.replace(minute=0, second=0)
    total = 24 * (JOURS_HISTORIQUE + JOURS_MESURES)
    reel = temps_simule(heure - timedelta(hours=total), total + 49, graine)

    historique = reel[reel.index < heure - timedelta(days=JOURS_MESURES)]
    historique.drop(columns="Rayonnement").rename_axis("Date_Heure") \
        .to_csv(P.CSV_HISTORIQUE, date_format=FORMAT)

    with open(P.CSV_MESURES, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(P.ENTETE_MESURES)
        nombre = JOURS_MESURES * 288
        for i in range(nombre):
            instant = maintenant - timedelta(minutes=5 * (nombre - 1 - i))
            if 700 <= i < 760:                     # une panne de 5 h, comme dans la vraie vie
                continue
            writer.writerow(une_mesure(reel, instant, i, hasard))

    # Ce que l'API aurait repondu : meme temps, avec ses erreurs
    api = reel.copy()
    api["Temperature"] = (api["Temperature"] + hasard.normal(0, 0.35, len(api))).round(1)
    recentes = api[(api.index >= heure - timedelta(days=JOURS_MESURES)) & (api.index <= heure + timedelta(hours=3))]
    with open(P.CSV_API, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(open_meteo.ENTETE)
        for instant, l in recentes.iterrows():
            demande = min(instant.to_pydatetime(), maintenant)
            writer.writerow([demande.strftime(FORMAT), instant.strftime(FORMAT), P.OPEN_METEO_MODELES[0],
                             l["Temperature"], l["Humidite"], l["Pression"], l["Precipitation"], "",
                             l["Nuages"], l["Vent"], l["Rayonnement"]])
    futur = api[api.index >= heure - timedelta(days=1)]
    noms = {v: k for k, v in open_meteo.VARIABLES.items()}
    horaire = {"time": [t.strftime("%Y-%m-%dT%H:%M") for t in futur.index]}
    for c in api:
        horaire[f"{noms[c]}_{P.OPEN_METEO_MODELES[0]}"] = futur[c].tolist()
    import json
    P.CACHE_API.write_text(json.dumps({"horodatage": time.time(), "donnees": {"hourly": horaire}}), encoding="utf-8")
    return reel


def prevoir():
    modeles = {"pluie": inference_edge.charger(P.MODELE_PLUIE), "biais": inference_edge.charger(P.MODELE_BIAIS)}
    resultat = inference_edge.calculer(modeles)
    inference_edge.enregistrer(resultat)
    return resultat


def faire_vivre(reel, arret):
    """Une mesure simulee par minute, une prevision toutes les 4 min, tant que la page est ouverte."""
    hasard, seq = np.random.default_rng(), JOURS_MESURES * 288
    while not arret.wait(60):
        with open(P.CSV_MESURES, "a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(une_mesure(reel, datetime.now(timezone.utc), seq, hasard))
        seq += 1
        if seq % 4 == 0:
            prevoir()


def preparer(graine=7):
    reel = fabriquer(graine)
    _, rapport = nettoyage.preparer()
    print("Rapport du nettoyage :", rapport)
    entrainer_biais.entrainer()
    entrainer_pluie.entrainer(evaluer_local=True)
    print("Prevision :", prevoir())
    return reel


def main():
    analyse = argparse.ArgumentParser(description="Demonstration avec des donnees simulees")
    analyse.add_argument("--sans-page", action="store_true", help="ne pas lancer le tableau de bord")
    analyse.add_argument("--port", type=int, default=8501)
    arguments = analyse.parse_args()
    print("DONNEES SIMULEES : aucun de ces chiffres n'est un resultat de la vraie station.\n")
    reel = preparer()
    if arguments.sans_page:
        return
    arret = threading.Event()
    threading.Thread(target=faire_vivre, args=(reel, arret), daemon=True).start()
    try:
        subprocess.run([sys.executable, "-m", "streamlit", "run", str(RACINE / "dashboard" / "app.py"),
                        "--server.port", str(arguments.port), "--browser.gatherUsageStats", "false"], check=False)
    except KeyboardInterrupt:
        pass
    finally:
        arret.set()


if __name__ == "__main__":
    main()
