#!/bin/bash
# Sauvegarde quotidienne des donnees (lancee par cron, voir installer_services.sh)
# Garde les 14 dernieres sauvegardes.
set -e
SOURCE="$HOME/meteo/donnees"
DESTINATION="$HOME/meteo/sauvegardes"
mkdir -p "$DESTINATION"
ARCHIVE="$DESTINATION/donnees_$(date +%Y-%m-%d).tar.gz"
# Code 1 de tar = un fichier a change pendant la lecture (une mesure est arrivee) : l'archive est bonne
code=0
tar -czf "$ARCHIVE.tmp" -C "$SOURCE" . || code=$?
if [ "$code" -gt 1 ]; then rm -f "$ARCHIVE.tmp"; echo "Sauvegarde impossible (tar : $code)" >&2; exit "$code"; fi
mv "$ARCHIVE.tmp" "$ARCHIVE"
# Le nom contient la date : le tri par nom est le tri par date
printf '%s\n' "$DESTINATION"/donnees_*.tar.gz | sort -r | tail -n +15 | tr '\n' '\0' | xargs -0 -r rm --
