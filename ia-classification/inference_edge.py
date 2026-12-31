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
from lecture import lire_csv, retirer_ligne_incomplete  # noqa: E402
import entrainer_biais  # noqa: E402
import entrainer_pluie  # noqa: E402

INTERVALLE_MIN_S = 240
AGE_MAX_MIN = 30          # au-dela, la derniere mesure ne decrit plus le temps qu'il fait
dernier_calcul = 0.0


ENTETE_PREVISIONS = ["Date_Heure", "Proba_pluie_3h", "dP_1h", "dP_3h", "Tendance",
                     "API_h1", "API_h2", "API_h3", "Corrigee_h1", "Corrigee_h2", "Corrigee_h3", "Pluie_prevue"]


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
    brutes = lire_csv(P.CSV_MESURES)
    if brutes is None:
        return None, None, None, ""
    age = (pd.Timestamp.now(tz="UTC") - brutes["Date_Heure"].max()).total_seconds() / 60
    if age > AGE_MAX_MIN:
        print(f"Derniere mesure vieille de {age:.0f} min : pas de prevision de pluie")
        return None, None, None, ""
    mesures, _ = nettoyage.nettoyer(brutes.sort_values("Date_Heure"))
    h = nettoyage.tendance_pression(nettoyage.grille_glissante(mesures))
    derniere = h.iloc[-1]
    if paquet is None:
        return None, derniere.get("dP_1h"), derniere.get("dP_3h"), derniere.get("Tendance", "")
    X = entrainer_pluie.caracteristiques(h).iloc[[-1]]
    if X.isna().any(axis=1).iloc[0]:
        print("Il faut environ 6 h de mesures sans long trou : pas encore de probabilite de pluie")
        return None, derniere["dP_1h"], derniere["dP_3h"], derniere["Tendance"]
    p = float(entrainer_pluie.probabilite(paquet, X)[0])
    return p, derniere["dP_1h"], derniere["dP_3h"], derniere["Tendance"]


def temperature_corrigee(paquet):
    """Temperature de l'API (cache, aucune requete) a +1..+3 h, brute et corrigee."""
    lignes = open_meteo.prevision_prochaines_heures(3)
    brute, corrigee = {}, {}
    if not lignes:
        return brute, corrigee
    api = pd.DataFrame(lignes)
    api["Date_Heure"] = pd.to_datetime(api["Date_Heure"], utc=True)
    api = api.set_index("Date_Heure").add_prefix("API_")
    maintenant = pd.Timestamp.now(tz="UTC").floor("1h")
    X = entrainer_biais.caracteristiques(api)
    for h in (1, 2, 3):
        heure = maintenant + pd.Timedelta(hours=h)
        if heure not in X.index:                  # heure absente du cache : ne pas decaler les suivantes
            brute[f"h{h}"] = corrigee[f"h{h}"] = None
            continue
        ligne = X.loc[heure]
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
        "pluie_prevue": None if p is None else bool(p >= seuil),
        "dP_1h": arrondi(dp1), "dP_3h": arrondi(dp3), "tendance": tendance or None,
        "api_brute_temp_c": brute,
        "api_corrigee_temp_c": corrigee,
        "modele": {
            "classif": modeles["pluie"]["version"] if modeles["pluie"] else None,
            "biais": modeles["biais"]["version"] if modeles["biais"] else None,
        },
    }


def enregistrer(resultat):
    chemin = P.CSV_PREVISIONS_PLUIE
    if chemin.exists():
        retirer_ligne_incomplete(chemin)
        with open(chemin, encoding="utf-8") as f:
            if f.readline().strip() != ",".join(ENTETE_PREVISIONS):      # ancien format : garde a part
                chemin.replace(chemin.with_name(f"previsions_pluie_avant_{int(time.time())}.csv"))
    nouveau = not chemin.exists()
    with open(P.CSV_PREVISIONS_PLUIE, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if nouveau:
            writer.writerow(ENTETE_PREVISIONS)
        b, c = resultat["api_brute_temp_c"], resultat["api_corrigee_temp_c"]
        writer.writerow([resultat["ts"], resultat["proba_pluie_3h"], resultat["dP_1h"],
                         resultat["dP_3h"], resultat["tendance"],
                         b.get("h1"), b.get("h2"), b.get("h3"),
                         c.get("h1"), c.get("h2"), c.get("h3"),
                         None if resultat["pluie_prevue"] is None else int(resultat["pluie_prevue"])])


def on_connect(client, userdata, flags, rc):
    if rc == 0:
        print("Connexion MQTT reussie")
        client.subscribe(P.TOPIC_MESURES, qos=1)
    else:
        P.refus_definitif(client, rc)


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
    try:
        P.boucle_mqtt(client)
    except KeyboardInterrupt:
        print("Arret de l'inference")
        client.disconnect()


if __name__ == "__main__":
    main()
