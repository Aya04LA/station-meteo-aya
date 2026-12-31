# ==================================================
# PARAMETRES COMMUNS DES SCRIPTS PYTHON D'AYA (Raspberry Pi 5)
# Valeurs lues dans serveur/.env (jamais publie) ou dans les variables
# d'environnement ; sinon valeurs par defaut ci-dessous.
# ==================================================

import os
from pathlib import Path


def lire_env(chemin):
    """Lit un fichier .env (lignes CLE=valeur)."""
    valeurs = {}
    if not chemin or not Path(chemin).is_file():
        return valeurs
    for ligne in Path(chemin).read_text(encoding="utf-8").splitlines():
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#") or "=" not in ligne:
            continue
        cle, valeur = ligne.split("=", 1)
        valeurs[cle.strip()] = valeur.strip().strip('"').strip("'")
    return valeurs


_ICI = Path(__file__).resolve().parent
_ENV = {}
for _f in (os.environ.get("METEO_ENV"), _ICI / ".env", Path.home() / "meteo" / "serveur" / ".env"):
    if _f and Path(_f).is_file():
        _ENV = lire_env(_f)
        break


def valeur(cle, defaut=""):
    return os.environ.get(cle, _ENV.get(cle, defaut))


# Dossiers sur le Raspberry Pi 5
DOSSIER = Path(valeur("METEO_DIR", str(Path.home() / "meteo")))
DOSSIER_DONNEES = DOSSIER / "donnees"
DOSSIER_MODELES = DOSSIER / "modeles"
DOSSIER_SAUVEGARDES = DOSSIER / "sauvegardes"
CSV_MESURES = Path(valeur("CSV_MESURES", str(DOSSIER_DONNEES / "mesures.csv")))
CSV_API = DOSSIER_DONNEES / "api_open_meteo.csv"
CACHE_API = DOSSIER_DONNEES / "cache_open_meteo.json"
ESSAI_API = DOSSIER_DONNEES / "essai_open_meteo.json"
CSV_HISTORIQUE = DOSSIER_DONNEES / "historique_open_meteo.csv"
CSV_HORAIRES = DOSSIER_DONNEES / "donnees_horaires.csv"
CSV_PREVISIONS = DOSSIER_DONNEES / "previsions.csv"           # ecrit par Kaoutar
CSV_PREVISIONS_PLUIE = DOSSIER_DONNEES / "previsions_pluie.csv"
MODELE_PLUIE = DOSSIER_MODELES / "modele_pluie.pkl"
MODELE_BIAIS = DOSSIER_MODELES / "modele_biais.pkl"
MARQUE_DEMO = DOSSIER / "DEMO"                 # fichier cree par demo/ : donnees simulees
METRIQUES_PLUIE = DOSSIER_MODELES / "metriques_pluie.json"
METRIQUES_BIAIS = DOSSIER_MODELES / "metriques_biais.json"

# MQTT
MQTT_HOST = valeur("MQTT_HOST", "localhost")
MQTT_PORT = int(valeur("MQTT_PORT", "1883"))
MQTT_USER = valeur("MQTT_USER", "")
MQTT_PASSWORD = valeur("MQTT_PASSWORD", "")
PREFIXE = valeur("MQTT_PREFIXE", "ismagi/ci3ia/kaoutar-aya/station")
STATION_ID = valeur("STATION_ID", "meteo-01")             # CONTRAT_INTERFACE.md section 1
TOPIC_MESURES = PREFIXE + "/mesures"
TOPIC_ETAT = PREFIXE + "/etat"
TOPIC_ALERTE = PREFIXE + "/alerte/pluie"
TOPIC_CONFIG = PREFIXE + "/config"
TOPIC_PREVISION_PLUIE = PREFIXE + "/prevision/pluie"
TOPIC_PREVISION_TP = PREFIXE + "/prevision/temp_press"         # publie par Kaoutar

# Site et API Open-Meteo (lecture seule, quota)
SITE_LAT = float(valeur("SITE_LAT", "34.0209"))
SITE_LON = float(valeur("SITE_LON", "-6.8416"))
OPEN_METEO_PERIODE_MIN = max(15, int(valeur("OPEN_METEO_PERIODE_MIN", "15")))
OPEN_METEO_MODELES = valeur("OPEN_METEO_MODELES", "best_match,ecmwf_ifs025").split(",")

# En-tete du CSV des mesures (CONTRAT_INTERFACE.md section 3)
ENTETE_MESURES = ["Date_Heure", "seq", "Temperature", "Humidite", "Pression", "Temp_BMP",
                  "Luminosite", "Pluie_brut", "Pluie", "Batterie", "RSSI"]


# Codes de refus MQTT qui demandent une correction humaine (protocole, identifiant, mot de passe, droits)
REFUS_MQTT = {1: "version du protocole refusee", 2: "identifiant client refuse",
              4: "nom d'utilisateur ou mot de passe faux", 5: "acces refuse (MQTT_USER / MQTT_PASSWORD dans .env)"}
CODE_REFUS = 78        # code de sortie : systemd ne relance pas, le service apparait dans "systemctl --failed"


def creer_dossiers():
    for d in (DOSSIER_DONNEES, DOSSIER_MODELES, DOSSIER_SAUVEGARDES):
        d.mkdir(parents=True, exist_ok=True)


def creer_client_mqtt(identifiant):
    """Client paho-mqtt compatible avec la version 1.6 (apt) et 2.x (pip)."""
    import paho.mqtt.client as mqtt
    try:
        client = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION1,
                             client_id=identifiant)
    except AttributeError:
        client = mqtt.Client(client_id=identifiant)
    if MQTT_USER:
        client.username_pw_set(MQTT_USER, MQTT_PASSWORD)
    return client


def refus_definitif(client, rc):
    """A appeler dans on_connect quand rc != 0 : arrete la boucle si reessayer ne sert a rien."""
    print(f"Connexion MQTT refusee ({rc}) : {REFUS_MQTT.get(rc, 'broker indisponible, nouvel essai')}")
    if rc in REFUS_MQTT:
        client.refus_mqtt = rc
        client.disconnect()


def boucle_mqtt(client):
    """loop_forever, puis sortie avec CODE_REFUS si le broker a refuse la connexion."""
    client.refus_mqtt = None
    client.connect(MQTT_HOST, MQTT_PORT, 60)
    client.loop_forever()
    if client.refus_mqtt:
        raise SystemExit(CODE_REFUS)
