"""Chaque lancement des tests travaille dans un dossier provisoire, jamais dans ~/meteo."""
import os
import sys
import tempfile
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[1]
os.environ["METEO_DIR"] = tempfile.mkdtemp(prefix="meteo-tests-")
os.environ["METEO_ENV"] = os.devnull
for d in ("serveur", "donnees", "ia-classification"):
    sys.path.insert(0, str(RACINE / d))

import parametres as P  # noqa: E402


@pytest.fixture
def dossier(tmp_path, monkeypatch):
    """Redirige tous les fichiers de parametres.py vers tmp_path."""
    ancien = P.DOSSIER
    for nom, v in list(vars(P).items()):
        if isinstance(v, Path) and nom.isupper() and (v == ancien or ancien in v.parents):
            monkeypatch.setattr(P, nom, tmp_path / v.relative_to(ancien))
    P.creer_dossiers()
    return tmp_path
