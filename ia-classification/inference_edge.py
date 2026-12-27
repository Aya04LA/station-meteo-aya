# ==================================================
# B6 : INFERENCE EDGE AI SUR LE RASPBERRY PI 5
# A chaque nouvelle mesure (au plus toutes les 4 min) :
#   1. tendance de pression dP 1 h / 3 h a partir de mesures.csv
#   2. probabilite de pluie dans les 3 h (modele_pluie.pkl)
#   3. temperature de l'API corrigee a +1, +2, +3 h (modele_biais.pkl + cache Open-Meteo)
#   4. publication sur <P>/prevision/pluie (retain) et ajout dans previsions_pluie.csv
#
# Utilisation :
#   python3 inference_edge.py              # service permanent (MQTT)
#   python3 inference_edge.py --une-fois   # un calcul, sans MQTT
# ==================================================

import argparse
import csv
import json
import pickle
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "serveur"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "donnees"))
import parametres as P  # noqa: E402
import open_meteo  # noqa: E402
import nettoyage  # noqa: E402
import entrainer_biais  # noqa: E402
import entrainer_pluie  # noqa: E402

INTERVALLE_MIN_S = 240
dernier_calcul = 0.0


def charger(chemin):
    if not chemin.exists():
        print(f"Modele absent : {chemin.name} (lancer l'entrainement)")
        return None
    with open(chemin, "rb") as f:
        paquet = pickle.load(f)
    print(f"Modele charge : {chemin.name} ({paquet['nom']} {paquet['version']})")
    return paquet


def proba_pluie(paquet):
    """Renvoie (probabilite, dP_1h, dP_3h, tendance) a partir des dernieres mesures."""
    if not P.CSV_MESURES.exists():
        return None, None, None, ""
    mesures, _ = nettoyage.nettoyer(nettoyage.charger_mesures())
    mesures = mesures[mesures.index >= mesures.index.max() - pd.Timedelta(hours=12)]
    h = nettoyage.horaire(mesures)
    h = nettoyage.tendance_pression(h)
    if len(h) == 0:
        return None, None, None, ""
    derniere = h.iloc[-1]
    if paquet is None:
        return None, derniere.get("dP_1h"), derniere.get("dP_3h"), derniere.get("Tendance", "")
    X = entrainer_pluie.caracteristiques(h).iloc[[-1]]
    if X.isna().any(axis=1).iloc[0]:
        print("Moins de 3 h de pression : pas de probabilite de pluie")
        return None, derniere["dP_1h"], derniere["dP_3h"], derniere["Tendance"]
    p = float(paquet["modele"].predict_proba(paquet["normaliseur"].transform(X[paquet["colonnes"]]))[0, 1])
    return p, derniere["dP_1h"], derniere["dP_3h"], derniere["Tendance"]


def temperature_corrigee(paquet):
    """Temperature de l'API (cache, aucune requete) a +1..+3 h, brute et corrigee."""
    lignes = open_meteo.prevision_prochaines_heures(3)
    brute, corrigee = {}, {}
    if not lignes:
        return brute, corrigee
    api = pd.DataFrame(lignes)
    api["Date_Heure"] = pd.to_datetime(api["Date_Heure"], utc=True)
    api = api.set_index("Date_Heure").add_prefix("API_").iloc[1:4]   # +1, +2, +3 h
    X = entrainer_biais.caracteristiques(api)
    for h, (heure, ligne) in enumerate(X.iterrows(), start=1):
        t_api = ligne["API_Temperature"]
        brute[f"h{h}"] = None if pd.isna(t_api) else round(float(t_api), 1)
        if paquet is not None and not ligne.isna().any():
            ecart = paquet["modele"].predict(paquet["normaliseur"].transform(
                ligne[paquet["colonnes"]].to_frame().T))[0]
            corrigee[f"h{h}"] = round(float(t_api + ecart), 1)
        else:
            corrigee[f"h{h}"] = brute[f"h{h}"]
    return brute, corrigee


def calculer(modeles):
    p, dp1, dp3, tendance = proba_pluie(modeles["pluie"])
    brute, corrigee = temperature_corrigee(modeles["biais"])
    seuil = modeles["pluie"]["seuil"] if modeles["pluie"] else 0.5
    arrondi = lambda v: None if v is None or pd.isna(v) else round(float(v), 1)  # noqa: E731
    return {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "proba_pluie_3h": None if p is None else round(p, 2),
        "pluie_prevue": None if p is None else p >= seuil,
        "dP_1h": arrondi(dp1), "dP_3h": arrondi(dp3), "tendance": tendance or None,
        "api_brute_temp_c": brute,
        "api_corrigee_temp_c": corrigee,
        "modele": {
            "classif": modeles["pluie"]["version"] if modeles["pluie"] else None,
            "biais": modeles["biais"]["version"] if modeles["biais"] else None,
        },
    }


def enregistrer(resultat):
    nouveau = not P.CSV_PREVISIONS_PLUIE.exists()
    with open(P.CSV_PREVISIONS_PLUIE, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if nouveau:
            writer.writerow(["Date_Heure", "Proba_pluie_3h", "dP_1h", "dP_3h", "Tendance",
                             "API_h1", "API_h2", "API_h3", "Corrigee_h1", "Corrigee_h2", "Corrigee_h3"])
        b, c = resultat["api_brute_temp_c"], resultat["api_corrigee_temp_c"]
        writer.writerow([resultat["ts"], resultat["proba_pluie_3h"], resultat["dP_1h"],
                         resultat["dP_3h"], resultat["tendance"],
                         b.get("h1"), b.get("h2"), b.get("h3"),
                         c.get("h1"), c.get("h2"), c.get("h3")])


def on_connect(client, userdata, flags, rc):
    if rc == 0:
        print("Connexion MQTT reussie")
        client.subscribe(P.TOPIC_MESURES, qos=1)
    else:
        print("Erreur de connexion MQTT :", rc)


def on_message(client, userdata, message):
    global dernier_calcul
    if message.retain or time.time() - dernier_calcul < INTERVALLE_MIN_S:
        return
    dernier_calcul = time.time()
    time.sleep(2)                     # laisse collecte_edge.py ecrire la ligne
    resultat = calculer(userdata)
    client.publish(P.TOPIC_PREVISION_PLUIE, json.dumps(resultat), qos=0, retain=True)
    enregistrer(resultat)
    print("Prevision pluie publiee :", json.dumps(resultat))


def main():
    analyse = argparse.ArgumentParser(description="Inference pluie + correction de biais")
    analyse.add_argument("--une-fois", action="store_true")
    arguments = analyse.parse_args()
    P.creer_dossiers()
    modeles = {"pluie": charger(P.MODELE_PLUIE), "biais": charger(P.MODELE_BIAIS)}
    if arguments.une_fois:
        print(json.dumps(calculer(modeles), indent=2))
        return
    client = P.creer_client_mqtt("rpi-inference-pluie")
    client.user_data_set(modeles)
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(P.MQTT_HOST, P.MQTT_PORT, 60)
    try:
        client.loop_forever()
    except KeyboardInterrupt:
        print("Arret de l'inference")
        client.disconnect()


if __name__ == "__main__":
    main()
