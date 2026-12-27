# donnees

`nettoyage.py` (tâche B5) produit `~/meteo/donnees/donnees_horaires.csv` :
1. **Nettoyage** : doublons, pression hors de 950-1050 hPa, humidité hors de 0-100 %, pics isolés de température (> 5 °C en moins de 10 min, dans les deux sens).
2. **Moyennes horaires** (UTC) ; pluie = 1 si au moins une mesure de l'heure était mouillée ; trous de 2 h au plus interpolés.
3. **Alignement avec l'API** : pour chaque heure, la prévision Open-Meteo la plus récente faite au plus 30 min après le début de l'heure (colonnes `API_*` pour `best_match` et `API2_*` pour ECMWF).
4. **Tendance de pression** : `dP_1h`, `dP_3h` et classe `baisse` / `stable` / `hausse` (seuil ±1 hPa en 3 h).

```bash
python3 nettoyage.py
```
