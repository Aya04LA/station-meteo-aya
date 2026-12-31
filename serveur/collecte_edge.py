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
import sys
import time
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import parametres as P

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "donnees"))
from lecture import retirer_ligne_incomplete  # noqa: E402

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
SEQ_MAX = 2 ** 32 - 1
AVANCE_MAX = timedelta(minutes=5)      # une mesure ne vient pas du futur : horloge de l'ESP32 fausse
RETARD_MAX = timedelta(days=1)
DOUBLON_SANS_TS_S = 50                 # sans horodatage, meme seq dans ce delai = doublon (periode mini : 60 s)
NB_RECUS = 500

fichier = None
writer = None
recus = OrderedDict()                  # (seq, ts) deja enregistres -> instant de reception


def ouvrir_csv():
    """Ouvre mesures.csv en ajout ; ecrit l'en-tete si le fichier est nouveau."""
    global fichier, writer
    P.creer_dossiers()
    morceau = retirer_ligne_incomplete(P.CSV_MESURES)
    if morceau:
        print("Derniere ligne incomplete (coupure ?), retiree :", morceau[:200])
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


def entier(v, mini, maxi):
    return isinstance(v, int) and not isinstance(v, bool) and mini <= v <= maxi


def horodatage(mesure):
    """(date UTC, vrai si elle vient de l'ESP32). Sinon : heure de reception.
    ts est garde s'il a moins de 1 jour de retard et moins de 5 min d'avance."""
    maintenant = datetime.now(timezone.utc)
    ts = mesure.get("ts")
    if isinstance(ts, str):
        try:
            t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            t = t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t.astimezone(timezone.utc)
            if -RETARD_MAX < t - maintenant < AVANCE_MAX:
                return t.strftime("%Y-%m-%dT%H:%M:%SZ"), True
        except (ValueError, OverflowError):
            pass
    return maintenant.strftime("%Y-%m-%dT%H:%M:%SZ"), False


def deja_recu(seq, date, date_esp32):
    """QoS 1 : un message peut arriver deux fois, meme en retard. Le seq seul ne suffit pas :
    il repart a zero quand l'ESP32 redemarre, et une vraie mesure serait perdue."""
    cle = (seq, date if date_esp32 else None)
    vu = recus.get(cle)
    if vu is not None and (date_esp32 or time.monotonic() - vu < DOUBLON_SANS_TS_S):
        return True
    recus[cle] = time.monotonic()
    recus.move_to_end(cle)
    while len(recus) > NB_RECUS:
        recus.popitem(last=False)
    return False


def valider(mesure):
    """Renvoie (ligne CSV, liste d'alertes) ou (None, raison du rejet)."""
    if not isinstance(mesure, dict):
        return None, ["le message n'est pas un objet JSON"]
    manquants = [c for c in CHAMPS_OBLIGATOIRES if c not in mesure]
    if manquants:
        return None, [f"champs manquants : {manquants}"]
    if mesure["station_id"] != P.STATION_ID:
        return None, [f"station inconnue : {str(mesure['station_id'])[:40]}"]
    if not entier(mesure["seq"], 0, SEQ_MAX):
        return None, ["seq doit etre un entier positif"]
    date, date_esp32 = horodatage(mesure)
    if deja_recu(mesure["seq"], date, date_esp32):
        return None, [f"doublon seq={mesure['seq']}"]

    alertes = []
    if mesure.get("ts") is not None and not date_esp32:
        alertes.append(f"ts={str(mesure['ts'])[:40]} invalide ou trop decale : heure de reception utilisee")
    pluie = mesure["pluie"]
    if not isinstance(pluie, bool):        # contrat section 3 : null ou invalide = case vide
        if pluie is not None:
            alertes.append("pluie n'est pas un booleen")
        pluie = None
    brut = mesure.get("pluie_brut")
    ligne = [
        date,
        mesure["seq"],
        nombre(mesure, "temp_c", alertes),
        nombre(mesure, "hum_pct", alertes),
        nombre(mesure, "press_hpa", alertes),
        nombre(mesure, "temp_bmp_c", alertes),
        nombre(mesure, "lum_pct", alertes),
        brut if entier(brut, 0, 4095) else None,
        None if pluie is None else int(pluie),
        nombre(mesure, "batt_v", alertes),
        nombre(mesure, "rssi_dbm", alertes),
    ]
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
        P.refus_definitif(client, rc)


def enregistrer(ligne):
    """Ajoute une ligne. Carte SD pleine ou retiree : on le dit et on reessaie a la mesure suivante."""
    global fichier
    try:
        if fichier is None:
            ouvrir_csv()
        writer.writerow(["" if v is None else v for v in ligne])
        fichier.flush()                   # enregistrement immediat sur la carte SD
        return True
    except OSError as erreur:
        print("MESURE PERDUE, ecriture impossible :", erreur)
        try:
            fichier.close()
        except (OSError, AttributeError):
            pass
        fichier = None
        return False


def on_message(client, userdata, message):
    texte = message.payload.decode("utf-8", errors="replace")
    if message.topic != P.TOPIC_MESURES:
        print(f"{message.topic} : {texte[:200]}")
        return
    if message.retain:
        return
    try:
        mesure = json.loads(texte)
    except (ValueError, RecursionError):      # JSON invalide, nombre geant, imbrication excessive
        print("JSON invalide ignore :", texte[:120])
        return
    ligne, alertes = valider(mesure)
    if ligne is None:
        print("Message rejete :", "; ".join(alertes))
        return
    if enregistrer(ligne):
        print("Donnees enregistrees :", ligne)
    if alertes:
        print("  attention :", "; ".join(alertes))


def publier_config(periode_s, seuil_pluie):
    if not 60 <= periode_s <= 3600 or not 0 < seuil_pluie < 1:
        raise SystemExit("PERIODE_S doit etre entre 60 et 3600, SEUIL_PLUIE entre 0 et 1")
    client = P.creer_client_mqtt("rpi-config")
    client.on_connect = lambda c, u, f, rc: rc and P.refus_definitif(c, rc)
    client.connect(P.MQTT_HOST, P.MQTT_PORT, 60)
    client.loop_start()
    info = client.publish(P.TOPIC_CONFIG,
                          json.dumps({"periode_s": periode_s, "seuil_pluie": seuil_pluie}),
                          qos=1, retain=True)
    try:
        info.wait_for_publish(10)
        publie = info.is_published()
    except (ValueError, RuntimeError):         # connexion refusee pendant l'attente
        publie = False
    client.disconnect()
    client.loop_stop()
    if not publie:
        raise SystemExit("Configuration NON publiee : broker injoignable ou acces refuse (voir serveur/.env)")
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
    try:
        P.boucle_mqtt(client)
    except KeyboardInterrupt:
        print("Arret de la collecte")
    finally:
        if fichier is not None:
            fichier.close()
        client.disconnect()


if __name__ == "__main__":
    main()
