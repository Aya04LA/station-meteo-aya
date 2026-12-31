#!/bin/bash
# ==================================================
# Installation des services systemd de la station (Raspberry Pi 5)
# A lancer APRES installer_rpi5.sh, depuis le dossier serveur/ :
#   bash installer_services.sh
# Organisation attendue sur le Pi :
#   ~/meteo/station-meteo-aya/       (ce depot)
#   ~/meteo/station-meteo-kaoutar/   (depot de Kaoutar, pour la prevision et sa page)
#   ~/meteo/donnees/  ~/meteo/modeles/  (donnees et modeles, hors Git)
# ==================================================
set -e
AYA="$(cd "$(dirname "$0")/.." && pwd)"
# Le .env contient les mots de passe MQTT : lisible par son proprietaire seulement
if [ -f "$AYA/serveur/.env" ]; then chmod 600 "$AYA/serveur/.env"; fi
KAOUTAR="$HOME/meteo/station-meteo-kaoutar"
VENV="$HOME/meteo/.venv"

creer_service() {   # nom, description, dossier, commande
  sudo tee "/etc/systemd/system/$1.service" > /dev/null <<UNIT
[Unit]
Description=Station meteo : $2
After=network-online.target mosquitto.service
Wants=network-online.target

[Service]
User=$USER
WorkingDirectory=$3
ExecStart=$4
Restart=on-failure
RestartSec=10
# 78 = mot de passe MQTT refuse : reessayer ne sert a rien, le service apparait dans "systemctl --failed"
RestartPreventExitStatus=78

[Install]
WantedBy=multi-user.target
UNIT
  echo "Service $1 cree"
}

creer_service meteo-collecte  "collecte MQTT vers CSV"            "$AYA/serveur"           "/usr/bin/python3 -u collecte_edge.py"
creer_service meteo-openmeteo "API Open-Meteo (1 requete / 15 min)" "$AYA/serveur"         "/usr/bin/python3 -u open_meteo.py"
creer_service meteo-inference "classification pluie et correction de biais" "$AYA/ia-classification" "/usr/bin/python3 -u inference_edge.py"
SERVICES="meteo-collecte meteo-openmeteo meteo-inference"

if [ -d "$KAOUTAR/ia-prevision" ]; then
  creer_service meteo-prevision "prevision temperature et pression" "$KAOUTAR/ia-prevision" "/usr/bin/python3 -u prevision_edge.py"
  ln -sf "$KAOUTAR/dashboard/previsions_ia.py" "$AYA/dashboard/pages/previsions_ia.py"
  SERVICES="$SERVICES meteo-prevision"
else
  echo "Depot de Kaoutar absent ($KAOUTAR) : service de prevision non installe"
fi

creer_service meteo-dashboard "tableau de bord Streamlit" "$AYA/dashboard" \
  "$VENV/bin/streamlit run app.py --server.address 0.0.0.0 --server.port 8501 --server.headless true"
SERVICES="$SERVICES meteo-dashboard"

# Sauvegarde quotidienne du CSV a 2 h du matin (crontab de l'utilisateur)
# "|| true" : grep renvoie une erreur s'il ne reste aucune ligne, et "set -e" ecrivait alors une crontab vide
{ crontab -l 2>/dev/null | grep -v sauvegarde_csv.sh || true
  echo "0 2 * * * bash \"$AYA/serveur/sauvegarde_csv.sh\""; } | crontab -

sudo systemctl daemon-reload
# shellcheck disable=SC2086   # une liste de noms separes par des espaces, volontairement sans guillemets
sudo systemctl enable --now $SERVICES
# shellcheck disable=SC2086
systemctl --no-pager --lines=0 status $SERVICES || true
echo "Tableau de bord : http://$(hostname -I | awk '{print $1}'):8501"
