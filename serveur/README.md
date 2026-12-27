# serveur (Python, Raspberry Pi 5)

Broker Mosquitto, collecte des mesures et API Open-Meteo (tâches B3 et B4).

| Fichier | Rôle |
|---|---|
| `installer_rpi5.sh` | `apt` : Mosquitto, paho-mqtt, NumPy, pandas, scikit-learn, Matplotlib, requests ; création du venv Streamlit |
| `installer_services.sh` | services systemd : collecte, Open-Meteo, inférence, prévision (Kaoutar), dashboard ; sauvegarde quotidienne par cron |
| `parametres.py` | lit `.env` (jamais publié) : MQTT, chemins, position, quota de l'API |
| `collecte_edge.py` | abonné à `<P>/mesures` : validation du JSON, puis ajout d'une ligne dans `~/meteo/donnees/mesures.csv` |
| `open_meteo.py` | API publique **en lecture seule**, **1 requête / 15 min au plus** (cache), nouvelles tentatives avec délai croissant, 2 sources (`best_match` et `ecmwf_ifs025`) |
| `sauvegarde_csv.sh` | archive quotidienne de `~/meteo/donnees` (14 jours gardés) |
| `mosquitto/securiser.sh` | après les essais : mots de passe et ACL (`acl.example`) |

## Installation

```bash
mkdir -p ~/meteo && cd ~/meteo
git clone https://github.com/Aya04LA/station-meteo-aya.git
git clone https://github.com/K40ut4r/station-meteo-kaoutar.git
cd station-meteo-aya/serveur
bash installer_rpi5.sh
cp .env.example .env && nano .env          # position du site, puis MQTT_USER et MQTT_PASSWORD après la sécurisation
bash installer_services.sh
```

## Vérifications

```bash
mosquitto_sub -h localhost -t "ismagi/ci3ia/kaoutar-aya/station/#" -v   # messages de l'ESP32
journalctl -u meteo-collecte -f                                          # lignes écrites dans le CSV
tail ~/meteo/donnees/mesures.csv
python3 open_meteo.py --une-fois                                         # requête (ou cache si moins de 15 min)
python3 collecte_edge.py --config 300 0.35                               # période et seuil de pluie de l'ESP32
```

## Sécurité
- `.env` est ignoré par Git. L'API Open-Meteo n'a pas besoin de clé.
- `allow_anonymous true` seulement pendant les essais en TP, puis `bash mosquitto/securiser.sh` : 3 utilisateurs (`meteo01`, `serveur`, `superviseur` en lecture seule) et une ACL.
- Les ports 1883 (MQTT) et 8501 (dashboard) restent sur le réseau local.
