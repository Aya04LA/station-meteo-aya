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
echo -e "listener 1883 0.0.0.0\nallow_anonymous true" | sudo tee /etc/mosquitto/conf.d/local.conf
sudo systemctl restart mosquitto

# Dossiers du projet + environnement virtuel pour Streamlit (absent des paquets apt)
mkdir -p ~/meteo/donnees ~/meteo/modeles ~/meteo/sauvegardes
python3 -m venv --system-site-packages ~/meteo/.venv
~/meteo/.venv/bin/pip install streamlit

sudo apt install -y git
python3 -c "import numpy, sklearn, paho.mqtt.client, pandas, matplotlib; print('Bibliotheques OK')"
echo "Adresse IP du Pi (à mettre dans secrets.h de l'ESP32) :"; hostname -I
echo "Etape suivante : cp .env.example .env (a remplir), puis bash installer_services.sh"
