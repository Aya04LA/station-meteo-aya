#!/bin/bash
# Installation du Raspberry Pi 5 (Raspberry Pi OS 64 bits Bookworm), d'après le cours AIoT et Edge AI
# Lancer sur le Pi : bash installer_rpi5.sh
set -e

sudo apt update
# Broker MQTT local
sudo apt install -y mosquitto mosquitto-clients
sudo systemctl enable mosquitto
# Bibliothèques Python (paquets système : le pip système est bloqué sur Raspberry Pi OS)
sudo apt install -y python3-paho-mqtt python3-numpy python3-pandas python3-sklearn \
                    python3-matplotlib python3-requests python3-venv

# Écoute sur le réseau local (essais en TP ; voir mosquitto/acl.example pour la suite)
# Si securiser.sh a deja ete lance, on ne rouvre pas le broker aux connexions anonymes.
if sudo grep -qs password_file /etc/mosquitto/conf.d/local.conf; then
  echo "Mosquitto est deja securise : configuration gardee"
else
  printf 'listener 1883 0.0.0.0\nallow_anonymous true\n' | sudo tee /etc/mosquitto/conf.d/local.conf
fi
sudo systemctl restart mosquitto

# Dossiers du projet + environnement virtuel pour Streamlit (absent des paquets apt)
mkdir -p ~/meteo/donnees ~/meteo/modeles ~/meteo/sauvegardes
python3 -m venv --system-site-packages ~/meteo/.venv
~/meteo/.venv/bin/pip install streamlit

sudo apt install -y git
python3 -c "import numpy, sklearn, paho.mqtt.client, pandas, matplotlib; print('Bibliotheques OK')"
echo "Adresse IP du Pi (à mettre dans secrets.h de l'ESP32) :"; hostname -I
echo "Etape suivante : cp .env.example .env (a remplir), chmod 600 .env, puis bash installer_services.sh"
