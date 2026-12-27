#!/bin/bash
# Sauvegarde quotidienne des donnees (lancee par cron, voir installer_services.sh)
# Garde les 14 dernieres sauvegardes.
set -e
SOURCE="$HOME/meteo/donnees"
DESTINATION="$HOME/meteo/sauvegardes"
mkdir -p "$DESTINATION"
tar -czf "$DESTINATION/donnees_$(date +%Y-%m-%d).tar.gz" -C "$SOURCE" .
ls -1t "$DESTINATION"/donnees_*.tar.gz | tail -n +15 | xargs -r rm --
