# Rapport : volet B (Aya)

Station météo locale et prévision à court terme (Sujet 15). Projet IoT ISMAGI, CI3 IA, avec Kaoutar (volet A).

> **Brouillon à compléter.** Les sections 📝 attendent les photos, les mesures et les résultats sur les données réelles de la station. Les résultats de la classification (§3.3) sont réels : ils viennent de l'historique Open-Meteo de Rabat. Les chiffres de la correction de biais (§3.4) viennent d'un **test sur des données simulées** : il faut les refaire après 3 jours de collecte.

## 1. PCB (B1, B2)
Carte porteuse 60 × 80 mm pour l'ESP32 DevKit V1 : pull-up du DHT, pont de la LDR, pont de mesure de la batterie (100 k/100 k + 100 nF), buzzer, LED, et connecteurs JST-XH sur le bord bas vers les presse-étoupes du boîtier de Kaoutar. Le capteur de pluie est alimenté par une GPIO (32), seulement pendant la mesure, pour limiter l'électrolyse. Seules des entrées ADC1 sont utilisées, car l'ADC2 ne marche pas avec le Wi-Fi.
Le schéma, la nomenclature et les règles de routage sont dans [pcb/SCHEMA.md](../pcb/SCHEMA.md).
📝 Captures KiCad (schéma, routage, vue 3D), photo de la carte soudée, résultats des tests électriques (continuité, tensions, scan I²C).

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
- doublons QoS 1 (même `seq`) ignorés ;
- `ts` de l'ESP32 gardé s'il est plausible, sinon heure de réception.

Test : 1 717 messages simulés, dont une température de 80 °C, une pression non numérique, un doublon, un JSON invalide et un message incomplet. Les 5 cas sont détectés et le CSV reste propre.

### 2.3 API Open-Meteo (`open_meteo.py`)
- Requête `GET` en lecture seule, **sans clé** : aucun secret.
- **Au plus 1 requête toutes les 15 min** : la réponse est mise en cache, et les autres scripts lisent le cache sans refaire de requête. La valeur de `.env` ne peut pas descendre sous 15 min.
- 4 tentatives espacées de 30, 60, 120 puis 240 s ; en cas d'échec, l'ancienne prévision est gardée.
- Extension : 2 sources dans la même requête (`best_match` et `ecmwf_ifs025`).

### 2.4 Nettoyage et alignement (`nettoyage.py`)
Doublons, valeurs hors bornes, pics isolés de température, moyennes horaires en UTC, jointure avec l'API sur l'heure, tendance de pression Δp sur 1 h et 3 h avec 3 classes (baisse ≤ −1 hPa, stable, hausse ≥ +1 hPa en 3 h).
📝 Rapport du nettoyage sur les vraies données (nombre de lignes supprimées par règle).

## 3. Intelligence artificielle sur le Raspberry Pi 5 (B6)

### 3.1 Classification pluie / pas de pluie
- **Cible** : au moins 0,2 mm de pluie entre t+1 h et t+3 h (historique) ; sur la station, le capteur de pluie mouillé dans les 3 h suivantes.
- **Variables** (toutes mesurables par la station) : Δp sur 1, 3 et 6 h, pression, humidité, variation de l'humidité sur 3 h, écart au point de rosée T − Td (formule de Magnus), heure en sinus et cosinus.
- **Modèles** : régression logistique et random forest, avec classes pondérées (il pleut dans 12,9 % des heures).
- **Choix** : validation croisée temporelle (`TimeSeriesSplit`, 4 plis), puis seuil de décision choisi pour maximiser le F1. Un découpage simple 70/15/15 mettait l'été (sans pluie) dans la validation : le choix du modèle était alors faussé.

### 3.2 Pourquoi pas la température absolue
Une première version utilisait la température absolue. Le modèle apprenait surtout la saison (« il fait froid, donc c'est l'hiver, donc il pleut ») : F1 = 0,17 sur le test. En remplaçant la température par l'écart au point de rosée et la variation de l'humidité, on obtient F1 = 0,28.

### 3.3 Résultats (test : 06/09/2026 au 24/12/2026, 2 631 heures, 228 avec pluie)
| Modèle | Précision | Rappel | F1 | AUC | VN / FP / FN / VP |
|---|---|---|---|---|---|
| Toujours sec | 0 | 0 | 0 | — | 2403 / 0 / 228 / 0 |
| Règle Δp 3 h ≤ −1 hPa | 0,08 | 0,17 | 0,11 | — | 1949 / 454 / 189 / 39 |
| **Régression logistique** (seuil 0,6) | **0,32** | **0,25** | **0,28** | 0,61 | 2280 / 123 / 171 / 57 |

En validation croisée, le F1 est de 0,36 et l'AUC de 0,74. Le modèle bat nettement les deux références, mais prévoir la pluie à 3 h avec une seule station reste difficile, car il manque la couverture nuageuse et le vent. Variables les plus utiles : écart au point de rosée, humidité, pression, Δp sur 6 h.
📝 Évaluation sur les mesures de la station (`entrainer_pluie.py --local`).

### 3.4 Correction de biais API → local
- Le modèle apprend l'écart `T_mesurée − T_API` en fonction de l'heure et de la température, de l'humidité, du vent, des nuages et du rayonnement donnés par l'API. Il n'utilise que des variables de l'API : la correction s'applique donc aussi aux heures futures (+1, +2, +3 h).
- Modèles comparés : écart moyen constant, Ridge, gradient boosting ; découpage chronologique 70/30.
- **Test sur des données simulées** (6 jours, avec un biais de +1,5 °C le jour et −0,8 °C la nuit) : MAE de l'API brute 0,87 °C → **0,22 °C** après correction. Cela prouve que la chaîne marche ; ce n'est pas un résultat réel.
📝 Résultats après au moins 3 jours de collecte réelle (`metriques_biais.json`).

### 3.5 Déploiement (`inference_edge.py`)
Service systemd abonné à `<P>/mesures`. Au plus toutes les 4 min, il publie sur `<P>/prevision/pluie` la probabilité de pluie, Δp, la tendance, et la température de l'API brute et corrigée à +1/+2/+3 h. Il lit le cache de l'API et ne fait aucune requête lui-même.
Test de bout en bout avec un broker MQTT et un faux ESP32 : message reçu, ligne écrite dans le CSV, les deux prévisions publiées en 2 s.

## 4. Tableau de bord Streamlit (B7)
Application multipage : page « Temps réel » (Aya) et page « Prévisions IA » (Kaoutar). Mesures en direct toutes les 30 s, état en ligne ou hors ligne (déduit de l'âge de la dernière mesure, car l'ESP32 dort entre deux mesures), batterie et Wi-Fi, historique de 6 h à 7 jours, comparaison mesures / API brute / API corrigée, bandeau d'alerte pluie.
📝 Captures d'écran avec les vraies données.

## 5. Sécurité (contrainte du sujet)
| Exigence | Mise en œuvre |
|---|---|
| API publique en lecture seule | `GET` uniquement, sans clé ; le JSON de l'ESP32 est en lecture seule (405 sur toute autre requête) |
| Limitation du débit | Open-Meteo : au plus 1 requête / 15 min avec cache ; ESP32 : 1 requête/s (429) ; inférences : au plus 1 calcul / 4 min |
| Aucun secret dans le code publié | `secrets.h` et `.env` dans `.gitignore` ; seuls les fichiers `*.example` sont publiés ; mots de passe Mosquitto saisis au clavier par `securiser.sh` |
| Réseau | broker et dashboard sur le réseau local uniquement ; ACL par rôle, compte de supervision en lecture seule |

## 6. Conclusion
📝 Bilan, limites et améliorations possibles : capteur de vent, réentraînement automatique chaque mois, Cloud pour un historique à distance (niveau Cloud du cours).
