# ia-classification (Python, Raspberry Pi 5)

Tâche B6 : **pluie / pas de pluie dans les 3 h** et **correction de biais API → local**. Tout s'entraîne et tourne sur le Pi 5.

| Script | Rôle |
|---|---|
| `telecharger_historique.py` | archive Open-Meteo sur 2 ans (même fichier que Kaoutar) |
| `entrainer_pluie.py` | régression logistique et random forest pondérées, validation croisée temporelle, seuil optimisé sur F1 → `modele_pluie.pkl` |
| `entrainer_biais.py` | écart T_mesurée − T_API selon l'heure, le vent, les nuages, le rayonnement et l'humidité de l'API → `modele_biais.pkl` (il faut 3 jours de collecte) |
| `inference_edge.py` | service : publie `<P>/prevision/pluie` (probabilité, Δp, API brute et corrigée à +1/+2/+3 h) |

```bash
python3 telecharger_historique.py
python3 entrainer_pluie.py
python3 ../donnees/nettoyage.py && python3 entrainer_biais.py   # après 3 jours de mesures
python3 inference_edge.py --une-fois
sudo systemctl restart meteo-inference
```

Résultats du test sur l'historique de Rabat (du 06/09/2026 au 24/12/2026) : F1 = **0,28** (précision 0,32, rappel 0,25) contre 0,11 pour la règle « la pression baisse de plus de 1 hPa en 3 h ». Prévoir la pluie avec les seuls capteurs de la station reste difficile ; le rapport l'explique.
