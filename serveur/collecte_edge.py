# ==================================================
# B3 : COLLECTE EDGE SUR LE RASPBERRY PI 5
# Abonnement a <P>/mesures (JSON de l'ESP32), validation du message selon
# CONTRAT_INTERFACE.md, puis ajout d'une ligne dans mesures.csv.
# Meme structure que le programme de collecte CSV du cours, mais avec un
# seul message JSON par cycle (plus de probleme de cycle incomplet).
#
# Utilisation :
#   python3 collecte_edge.py                       # service permanent
#   python3 collecte_edge.py --config 300 0.35     # publie <P>/config (retain) puis quitte
# ==================================================

import argparse
import csv
import json
import time
from datetime import datetime, timedelta, timezone

import parametres as P

# Bornes physiques : une valeur en dehors est remplacee par une case vide
BORNES = {
    "temp_c": (-40.0, 60.0),
    "hum_pct": (0.0, 100.0),
    "press_hpa": (870.0, 1085.0),
    "temp_bmp_c": (-40.0, 85.0),
    "lum_pct": (0.0, 100.0),
    "batt_v": (0.0, 5.0),
    "rssi_dbm": (-120, 0),
}
CHAMPS_OBLIGATOIRES = ["station_id", "seq", "pluie"]

fichier = None
writer = None
derniers_seq = {}


def ouvrir_csv():
    """Ouvre mesures.csv en ajout ; ecrit l'en-tete si le fichier est nouveau."""
    global fichier, writer
    P.creer_dossiers()
    nouveau = not P.CSV_MESURES.exists() or P.CSV_MESURES.stat().st_size == 0
    fichier = open(P.CSV_MESURES, "a", newline="", encoding="utf-8")
    writer = csv.writer(fichier)
    if nouveau:
        writer.writerow(P.ENTETE_MESURES)
        fichier.flush()


def nombre(mesure, cle, alertes):
    """Nombre valide dans les bornes, sinon None (case vide dans le CSV)."""
    v = mesure.get(cle)
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        alertes.append(f"{cle} n'est pas un nombre")
        return None
    mini, maxi = BORNES.get(cle, (float("-inf"), float("inf")))
    if not mini <= v <= maxi:
        alertes.append(f"{cle}={v} hors bornes")
        return None
    return v


def horodatage(mesure):
    """ts de l'ESP32 s'il est plausible (+/- 1 jour), sinon heure de reception."""
    maintenant = datetime.now(timezone.utc)
    ts = mesure.get("ts")
    if isinstance(ts, str):
        try:
            t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            if abs(t - maintenant) < timedelta(days=1):
                return t.strftime("%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            pass
    return maintenant.strftime("%Y-%m-%dT%H:%M:%SZ")


def valider(mesure):
    """Renvoie (ligne CSV, liste d'alertes) ou (None, raison du rejet)."""
    if not isinstance(mesure, dict):
        return None, ["le message n'est pas un objet JSON"]
    manquants = [c for c in CHAMPS_OBLIGATOIRES if c not in mesure]
    if manquants:
        return None, [f"champs manquants : {manquants}"]
    if not isinstance(mesure["seq"], int) or not isinstance(mesure["pluie"], bool):
        return None, ["seq doit etre un entier et pluie un booleen"]

    # QoS 1 : un message peut arriver deux fois ; on ignore le doublon
    station = mesure["station_id"]
    if derniers_seq.get(station) == mesure["seq"]:
        return None, [f"doublon seq={mesure['seq']}"]

    alertes = []
    ligne = [
        horodatage(mesure),
        mesure["seq"],
        nombre(mesure, "temp_c", alertes),
        nombre(mesure, "hum_pct", alertes),
        nombre(mesure, "press_hpa", alertes),
        nombre(mesure, "temp_bmp_c", alertes),
        nombre(mesure, "lum_pct", alertes),
        mesure.get("pluie_brut") if isinstance(mesure.get("pluie_brut"), int) else None,
        1 if mesure["pluie"] else 0,
        nombre(mesure, "batt_v", alertes),
        nombre(mesure, "rssi_dbm", alertes),
    ]
    derniers_seq[station] = mesure["seq"]
    return ligne, alertes


# --------------------------------------------------
# MQTT
# --------------------------------------------------

def on_connect(client, userdata, flags, rc):
    if rc == 0:
        print("Connexion MQTT reussie")
        client.subscribe([(P.TOPIC_MESURES, 1), (P.TOPIC_ETAT, 1), (P.TOPIC_ALERTE, 1)])
        print("Abonnement :", P.TOPIC_MESURES, P.TOPIC_ETAT, P.TOPIC_ALERTE)
    else:
        print("Erreur de connexion MQTT :", rc)


def on_message(client, userdata, message):
    texte = message.payload.decode("utf-8", errors="replace")
    if message.topic != P.TOPIC_MESURES:
        print(f"{message.topic} : {texte}")
        return
    if message.retain:
        return
    try:
        mesure = json.loads(texte)
    except json.JSONDecodeError:
        print("JSON invalide ignore :", texte[:120])
        return
    ligne, alertes = valider(mesure)
    if ligne is None:
        print("Message rejete :", "; ".join(alertes))
        return
    writer.writerow(["" if v is None else v for v in ligne])
    fichier.flush()                       # enregistrement immediat sur la carte SD
    print("Donnees enregistrees :", ligne)
    if alertes:
        print("  attention :", "; ".join(alertes))


def publier_config(periode_s, seuil_pluie):
    client = P.creer_client_mqtt("rpi-config")
    client.connect(P.MQTT_HOST, P.MQTT_PORT, 60)
    client.loop_start()
    info = client.publish(P.TOPIC_CONFIG,
                          json.dumps({"periode_s": periode_s, "seuil_pluie": seuil_pluie}),
                          qos=1, retain=True)
    info.wait_for_publish()
    time.sleep(0.5)
    client.loop_stop()
    client.disconnect()
    print(f"Configuration publiee sur {P.TOPIC_CONFIG}")


def main():
    analyse = argparse.ArgumentParser(description="Collecte MQTT -> CSV")
    analyse.add_argument("--config", nargs=2, metavar=("PERIODE_S", "SEUIL_PLUIE"),
                         help="publier la configuration de l'ESP32 puis quitter")
    arguments = analyse.parse_args()
    if arguments.config:
        publier_config(int(arguments.config[0]), float(arguments.config[1]))
        return

    ouvrir_csv()
    print("Fichier CSV :", P.CSV_MESURES)
    client = P.creer_client_mqtt("rpi-collecte")
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(P.MQTT_HOST, P.MQTT_PORT, 60)
    try:
        client.loop_forever()
    except KeyboardInterrupt:
        print("Arret de la collecte")
    finally:
        fichier.close()
        client.disconnect()


if __name__ == "__main__":
    main()
