# Rapport : volet B (Aya)

Station météo locale et prévision à court terme (Sujet 15). Projet IoT ISMAGI, CI3 IA, avec Kaoutar (volet A).

> **Brouillon à compléter.** Les sections 📝 attendent les photos, les mesures et les résultats sur les données réelles de la station. Les résultats de la classification (§3.3) viennent de l'historique Open-Meteo de Rabat : ce sont des valeurs **recalculées par un modèle météo (réanalyse)**, pas des mesures de notre station. Les chiffres de la correction de biais (§3.4) viennent d'un **test sur des données simulées** : il faut les refaire après 3 jours de collecte.

📝 **Introduction** à écrire par Aya : le problème, l'objectif, le partage du travail avec Kaoutar.

## 1. PCB (B1, B2)
Carte porteuse 60 × 80 mm pour l'ESP32 DevKit V1 : pull-up du DHT, pont de la LDR, pont de mesure de la batterie (100 k/100 k + 100 nF), buzzer, LED, et connecteurs JST-XH sur le bord bas vers les presse-étoupes du boîtier de Kaoutar. Le capteur de pluie est alimenté par une GPIO (32), seulement pendant la mesure, pour limiter l'électrolyse. Seules des entrées ADC1 sont utilisées, car l'ADC2 ne marche pas avec le Wi-Fi.
**Une erreur trouvée avant la commande.** Dans la première version, les rayons qui relient les pastilles GND au plan de masse touchaient les broches voisines (pas de 2,5 mm) : 3V3, VIN et VBAT étaient en court-circuit avec GND. Le script de contrôle affichait « aucune erreur », car il ne comparait pas le plan de masse aux autres nets. La v2 corrige le tracé et le contrôle. Un second script relit les fichiers Gerber écrits et recompte les liaisons, et KiCad 8 confirme : 15 nets, aucun court-circuit, aucune liaison manquante.
La liste des connexions, la nomenclature et les règles de routage sont dans [pcb/SCHEMA.md](../pcb/SCHEMA.md).
📝 Captures du routage et de la vue 3D (`pcb/apercus/`), photo de la carte soudée, résultats des tests électriques (continuité, tensions, scan I²C).

## 2. Serveur et données sur le Raspberry Pi 5 (B3, B4, B5)

### 2.1 Architecture (cours « Réseaux IoT, passerelle, Edge et Cloud »)
```
ESP32 (Edge : mesure, alerte immédiate)
   │ Wi-Fi, MQTT (réseau local)
Raspberry Pi 5 (passerelle + Fog/Edge AI)
   ├─ Mosquitto (broker local)
   ├─ collecte_edge.py   → mesures.csv
   ├─ open_meteo.py      → api_open_meteo.csv (API publique, lecture seule, 1 requête / 15 min)
   ├─ prevision_edge.py  → <P>/prevision/temp_press   (Kaoutar)
   ├─ inference_edge.py  → <P>/prevision/pluie
   └─ Streamlit :8501    → tableau de bord sur le réseau local
```
Le broker est **local** et non public comme au début du cours. La station continue donc de fonctionner sans Internet ; seule l'API Open-Meteo en a besoin.

### 2.2 Collecte (`collecte_edge.py`)
Elle reprend le programme de collecte CSV du cours. Un seul message JSON par cycle évite le problème du « cycle incomplet » des topics séparés. Validation du message :
- champs obligatoires (`station_id`, `seq`, `pluie`) et types ;
- bornes physiques : une valeur hors bornes donne une case vide, jamais une fausse valeur ;
- `pluie` à `null` (capteur en défaut) : case vide, le reste de la mesure est gardé ;
- doublons QoS 1 ignorés, même en retard (même `seq` **et** même `ts`, car `seq` repart de zéro quand l'ESP32 redémarre) ;
- `ts` de l'ESP32 converti en UTC et gardé s'il a moins de 1 jour de retard et moins de 5 min d'avance, sinon heure de réception ;
- après une coupure de courant, la ligne à moitié écrite est retirée du CSV.

Les tests automatiques (`tests/test_collecte.py`) vérifient chaque cas : valeur hors bornes (case vide), doublon, JSON invalide ou hostile, message incomplet, station inconnue (rejetés), carte SD pleine.

### 2.3 API Open-Meteo (`open_meteo.py`)
- Requête `GET` en lecture seule, **sans clé** : aucun secret.
- **Au plus 1 requête toutes les 15 min** : la réponse est mise en cache, et les autres scripts lisent le cache sans refaire de requête. La valeur de `.env` ne peut pas descendre sous 15 min.
- Réseau coupé : 3 essais espacés de 30 et 60 s. Refus du serveur (quota, erreur) : pas de nouvel essai immédiat, on attend 30, 60 puis 120 min. L'ancienne prévision est gardée.
- Extension : 2 sources dans la même requête (`best_match` et `ecmwf_ifs025`).

### 2.4 Nettoyage et alignement (`nettoyage.py`)
Doublons, valeurs hors bornes, pics isolés de température, moyennes horaires en UTC **centrées sur l'heure** (la valeur de 14:00 est la moyenne de 13:30 à 14:30, car l'API donne la valeur à 14:00 ; une moyenne de 14:00 à 15:00 créerait une fausse erreur d'une demi-heure), trous de 2 h au plus interpolés, jointure avec l'API sur l'heure, tendance de pression Δp sur 1 h et 3 h avec 3 classes (baisse ≤ −1 hPa, stable, hausse ≥ +1 hPa en 3 h).
📝 Rapport du nettoyage sur les vraies données (nombre de lignes supprimées par règle).

## 3. Intelligence artificielle sur le Raspberry Pi 5 (B6)

### 3.1 Classification pluie / pas de pluie
- **Cible** : au moins 0,2 mm de pluie entre t+1 h et t+3 h (historique) ; sur la station, le capteur de pluie mouillé dans les 3 h suivantes.
- **Variables** (toutes mesurables par la station) : Δp sur 1, 3 et 6 h, pression, humidité, variation de l'humidité sur 3 h, écart au point de rosée T − Td (formule de Magnus), heure en sinus et cosinus.
- **Modèles** : régression logistique et random forest, avec classes pondérées, car la pluie est rare : 12,9 % des heures de l'historique sont **suivies** de pluie dans les 3 h (8,7 % sur la période de test).
- **Choix** : validation croisée temporelle (`TimeSeriesSplit`, 4 plis), puis seuil de décision choisi pour maximiser le F1. La probabilité est ensuite calibrée (méthode de Platt) : les classes pondérées la rendent trop haute. La calibration ne change ni l'ordre des prévisions, ni le F1, ni l'AUC.
- **Attention aux heures** : la précipitation d'Open-Meteo à l'heure h est la somme de l'heure **précédente** (h−1 à h).
- Un découpage simple 70/15/15 mettait l'été (sans pluie) dans la validation : le choix du modèle était alors faussé.

### 3.2 Pourquoi pas la température absolue
Une première version utilisait la température absolue. Le modèle apprenait surtout la saison (« il fait froid, donc c'est l'hiver, donc il pleut ») : F1 = 0,17 sur le test. En remplaçant la température par l'écart au point de rosée et la variation de l'humidité, on obtient F1 = 0,28. **Limite :** ces deux versions ont été comparées sur la période de test elle-même. Le 0,28 est donc un peu optimiste ; seules de nouvelles données le confirmeront.

### 3.3 Résultats (test : 06/09/2026 au 24/12/2026, 2 631 heures, 228 avec pluie)
| Modèle | Précision | Rappel | F1 | AUC | VN / FP / FN / VP |
|---|---|---|---|---|---|
| Toujours sec | 0 | 0 | 0 | — | 2403 / 0 / 228 / 0 |
| Toujours pluie | 0,09 | 1 | 0,16 | — | 0 / 2403 / 0 / 228 |
| Règle Δp 3 h ≤ −1 hPa | 0,08 | 0,17 | 0,11 | — | 1949 / 454 / 189 / 39 |
| **Régression logistique** (seuil 0,6) | **0,32** | **0,25** | **0,28** | 0,61 | 2280 / 123 / 171 / 57 |

En validation croisée, le F1 est de 0,36 et l'AUC de 0,74 ; sur le test, 0,28 et 0,61. Le modèle fait mieux que les trois références, mais l'écart avec « toujours pluie » (0,16) est modeste, et il rate 3 heures de pluie sur 4 (rappel 0,25). La baisse de l'AUC montre qu'il généralise mal. Prévoir la pluie à 3 h avec une seule station reste difficile, car il manque la couverture nuageuse et le vent. Variables les plus utiles : écart au point de rosée, humidité, pression, Δp sur 6 h.
📝 Relancer `telecharger_historique.py --debut … --fin …` puis `entrainer_pluie.py` : le script affiche maintenant aussi la **persistance** (« il a plu dans les 3 dernières heures, donc il va pleuvoir »), la référence la plus difficile à battre, et le score de Brier. Compléter le tableau et garder `metriques_pluie.json`.
📝 Comparer avec la probabilité de pluie d'Open-Meteo (`Proba_precip` dans `api_open_meteo.csv`) sur les jours de collecte.
📝 Évaluation sur les mesures de la station (`entrainer_pluie.py --local`).

### 3.4 Correction de biais API → local
- Le modèle apprend l'écart `T_mesurée − T_API` en fonction de l'heure et de la température, de l'humidité, du vent, des nuages et du rayonnement donnés par l'API. Il n'utilise que des variables de l'API : la correction s'applique donc aussi aux heures futures (+1, +2, +3 h).
- Modèles comparés : aucune correction, écart moyen constant, Ridge, gradient boosting. Le choix se fait par validation temporelle sur les 70 % premières heures ; les 30 % dernières servent seulement à mesurer l'erreur. Si la station n'a pas de biais, le script garde l'API sans la corriger.
- **Test sur des données simulées** (`python demo/lancer_demo.py --sans-page`, 6 jours avec un biais ajouté par nous) : la correction retrouve ce biais et l'erreur diminue fortement. Cela prouve que la chaîne marche ; ce n'est pas un résultat réel, donc nous ne donnons pas de chiffre ici.
📝 Résultats après au moins 3 jours de collecte réelle (`metriques_biais.json`).

### 3.5 Déploiement (`inference_edge.py`)
Service systemd abonné à `<P>/mesures`. La tendance de pression est calculée entre la dernière mesure et les mesures faites exactement 1, 3 et 6 h avant : il faut donc environ 6 h de collecte. Aucune prévision n'est faite si la dernière mesure a plus de 30 min. Au plus toutes les 4 min, il publie sur `<P>/prevision/pluie` la probabilité de pluie, Δp, la tendance, et la température de l'API brute et corrigée à +1/+2/+3 h. Il lit le cache de l'API et ne fait aucune requête lui-même.
Test de bout en bout avec un broker MQTT et un faux ESP32 : message reçu, ligne écrite dans le CSV, prévision publiée environ 2 s après (`tests/test_chaine.py`).

## 4. Tableau de bord Streamlit (B7)
Application multipage : page « Temps réel » (Aya) et page « Prévisions IA » (Kaoutar). Mesures en direct toutes les 30 s, état en ligne ou hors ligne (déduit de l'âge de la dernière mesure, car l'ESP32 dort entre deux mesures), batterie et Wi-Fi, capteurs en panne nommés, historique de 6 h à 7 jours, comparaison mesures / API brute / API corrigée, bandeau d'alerte pluie. Une information trop vieille n'est jamais montrée comme actuelle : station hors ligne après 11 min, prévision ignorée après 30 min.
📝 Captures d'écran avec les vraies données.

## 5. Sécurité (contrainte du sujet)
| Exigence | Mise en œuvre |
|---|---|
| API publique en lecture seule | `GET` uniquement, sans clé ; le JSON de l'ESP32 est en lecture seule (405 sur toute autre requête) |
| Limitation du débit | Open-Meteo : au plus 1 requête / 15 min avec cache ; ESP32 : 1 requête/s (429) ; inférences : au plus 1 calcul / 4 min |
| Aucun secret dans le code publié | `secrets.h` et `.env` dans `.gitignore` ; seuls les fichiers `*.example` sont publiés ; mots de passe Mosquitto saisis au clavier par `securiser.sh` |
| Réseau | broker et dashboard sur le réseau local uniquement ; ACL par rôle, compte de supervision en lecture seule |

## 6. Conclusion
📝 À écrire par Aya : ce que j'ai appris, ce qui a été difficile. Bilan, limites et améliorations possibles : capteur de vent, réentraînement automatique chaque mois, Cloud pour un historique à distance (niveau Cloud du cours).

## Bibliographie
📝 À compléter avec le cours et les documents vraiment consultés.
- Open-Meteo, documentation des API *Forecast* et *Historical Weather* : <https://open-meteo.com/en/docs>
- scikit-learn, guide de l'utilisateur (`TimeSeriesSplit`, calibration des probabilités) : <https://scikit-learn.org/stable/user_guide.html>
- Mosquitto, page de manuel de `mosquitto.conf` (ACL, mots de passe) : <https://mosquitto.org/man/mosquitto-conf-5.html>
- KiCad 8, documentation de l'éditeur de PCB : <https://docs.kicad.org/8.0/>
