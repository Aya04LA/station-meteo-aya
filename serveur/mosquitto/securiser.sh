#!/bin/bash
# ==================================================
# Securisation de Mosquitto apres les premiers essais (B3)
#  - plus de connexion anonyme
#  - un utilisateur par role (ESP32, scripts du Pi, supervision MQTTX)
#  - droits limites par l'ACL (acl.example)
# Les mots de passe sont demandes au clavier : ils ne sont jamais ecrits dans Git.
# Lancer sur le Pi depuis serveur/mosquitto : bash securiser.sh
# ==================================================
set -e
sudo cp acl.example /etc/mosquitto/acl
for utilisateur in meteo01 serveur superviseur; do
  echo "Mot de passe pour l'utilisateur MQTT '$utilisateur' :"
  if [ -f /etc/mosquitto/passwd ]; then
    sudo mosquitto_passwd /etc/mosquitto/passwd "$utilisateur"
  else
    sudo mosquitto_passwd -c /etc/mosquitto/passwd "$utilisateur"
  fi
done
sudo chown mosquitto: /etc/mosquitto/passwd /etc/mosquitto/acl
sudo chmod 640 /etc/mosquitto/passwd /etc/mosquitto/acl
sudo tee /etc/mosquitto/conf.d/local.conf > /dev/null <<CONF
listener 1883 0.0.0.0
allow_anonymous false
password_file /etc/mosquitto/passwd
acl_file /etc/mosquitto/acl
CONF
sudo systemctl restart mosquitto
echo "Mosquitto securise. Mettre a jour :"
echo " - secrets.h de l'ESP32 : MQTT_USER=meteo01 et son mot de passe"
echo " - serveur/.env du Pi   : MQTT_USER=serveur et son mot de passe"
echo " - MQTTX               : utilisateur superviseur"
