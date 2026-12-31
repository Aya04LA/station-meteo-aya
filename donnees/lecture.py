# ==================================================
# LECTURE DES CSV : une ligne abimee ne doit jamais tout bloquer
# Une coupure de courant peut laisser une ligne a moitie ecrite. Les lignes
# illisibles ou sans date valide sont ignorees, les autres sont gardees.
# ==================================================

import os
from pathlib import Path

import pandas as pd


def lire_csv(chemin, dates=("Date_Heure",)):
    """DataFrame des lignes lisibles, ou None si le fichier est absent, vide ou sans ligne valide."""
    chemin = Path(chemin)
    if not chemin.exists() or chemin.stat().st_size == 0:
        return None
    try:
        df = pd.read_csv(chemin, on_bad_lines="skip", encoding_errors="replace")
    except pd.errors.EmptyDataError:
        return None
    if any(c not in df.columns for c in dates):
        return None
    for c in dates:
        # format fixe : une date coupee ("2026-12-2") devient une date invalide, pas une fausse date
        df[c] = pd.to_datetime(df[c], format="%Y-%m-%dT%H:%M:%SZ", utc=True, errors="coerce")
    df = df.dropna(subset=list(dates))
    return None if df.empty else df


def retirer_ligne_incomplete(chemin):
    """Apres une coupure, le fichier peut finir au milieu d'une ligne : la mesure suivante serait
    collee au morceau, et un nombre coupe ("1" pour "14.6") passerait pour une vraie valeur.
    Retire ce morceau et le renvoie ("" si le fichier est sain)."""
    chemin = Path(chemin)
    if not chemin.exists():
        return ""
    with open(chemin, "rb+") as f:
        contenu = f.read()
        fin = contenu.rfind(b"\n") + 1
        if fin == len(contenu):
            return ""
        f.truncate(fin)
    return contenu[fin:].decode("utf-8", errors="replace")


def ecrire_atomique(chemin, texte):
    """Ecrit a cote puis remplace : un lecteur ne voit jamais un fichier a moitie ecrit."""
    chemin = Path(chemin)
    provisoire = chemin.with_name(chemin.name + ".tmp")
    provisoire.write_text(texte, encoding="utf-8")
    os.replace(provisoire, chemin)
