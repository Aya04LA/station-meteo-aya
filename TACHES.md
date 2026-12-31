# Tâches d'Aya (volet B : PCB, Raspberry Pi 5 en Python, données, classification IA) : 46 h

`<P>` = préfixe MQTT `ismagi/ci3ia/kaoutar-aya/station` (voir CONTRAT_INTERFACE.md).

Les cases se cochent directement sur GitHub. Chaque bloc peut aussi devenir une *Issue* (titre = ligne en gras).

> **État au 31/12/2026 :** tout le code de ce volet est écrit et testé sur PC (`pytest`), et le PCB v2 est prêt à commander (voir « État du projet » dans le README). Les cases restent à cocher après les essais sur le vrai matériel.

## B1. PCB : schéma et routage : 8 h (J2 → J3)
- [ ] **Schéma** KiCad/EasyEDA : ESP32 DevKit V1 sur connecteurs femelles, DHT22 (pull-up 10 kΩ), BMP280 I²C, pont LDR 10 kΩ, LM393 de pluie commandé par GPIO32, pont batterie 100k/100k, buzzer, LED 220 Ω (3 h)
- [ ] Respecter le brochage du `CONTRAT_INTERFACE.md` (§5) (0,5 h)
- [ ] **Routage** : carte **60 × 80 mm**, 4 trous **Ø3,2 à 53 × 73**, composants ≤ 25 mm, connecteurs JST-XH sur le bord bas (3,5 h)
- [ ] Contrôle DRC, export Gerber, **commande au plus tard à J3** (sinon gravure au fablab ou plaque à pastilles) (1 h)

## B2. Fabrication du PCB : 4 h (J7)
- [ ] Soudure (connecteurs femelles de l'ESP32, résistances, JST, buzzer, LED) (2 h)
- [ ] Tests électriques : continuité, absence de court-circuit 3,3 V/GND, tensions, scan I²C (1,5 h)
- [ ] Essai dans le boîtier imprimé par Kaoutar (entretoises, presse-étoupes) (0,5 h)

## B3. Raspberry Pi 5 : broker et collecte (Python) : 6 h (J4)
- [ ] Raspberry Pi OS 64 bits sur le Pi 5, SSH, puis `serveur/installer_rpi5.sh` (Mosquitto + bibliothèques `apt`) (1,5 h)
- [ ] Script `collecte_edge.py` : abonnement à `<P>/mesures`, validation du JSON (schéma du contrat), ajout d'une ligne dans `mesures.csv` (2,5 h)
- [ ] Service systemd + test de réception réel depuis l'ESP32 de Kaoutar (MQTTX et `mosquitto_sub`) (1 h)
- [ ] Sécurisation : mots de passe + ACL Mosquitto (`acl.example`), sauvegarde quotidienne du CSV (1 h)

## B4. API Open-Meteo (Python) : 5 h (J5)
- [ ] Client `open_meteo.py` en lecture seule : prévision horaire T, HR, pression, précipitations pour la position du site (1,5 h)
- [ ] Cache local + **au plus 1 requête toutes les 15 min** + nouvelle tentative avec délai croissant (1,5 h)
- [ ] Extension : 2ᵉ source (autre modèle d'Open-Meteo, ex. `ecmwf_ifs` ou `icon`) pour comparer plusieurs sources (2 h)

## B5. Nettoyage et alignement des données (Python, pandas) : 5 h (J6)
- [ ] Nettoyage : valeurs aberrantes (sauts > 5 °C en 5 min, pression hors de 950-1050 hPa), doublons, trous (1,5 h)
- [ ] Alignement temporel mesures ↔ API (rééchantillonnage horaire, jointure en UTC) (1,5 h)
- [ ] Calcul de la tendance de pression Δp sur 1 h et 3 h (et classes OMM : hausse / stable / baisse) (2 h)

## B6. IA (Python, sur le Raspberry Pi 5) : classification de la pluie et correction de biais : 8 h (J9)
- [ ] Pré-entraînement de la classification pluie/non (Δp 1 h, Δp 3 h, HR, T) sur l'historique Open-Meteo, avec une régression logistique de référence puis un random forest (3 h)
- [ ] Évaluation : matrice de confusion, précision, rappel et F1 (la classe pluie est rare → classes pondérées) (1,5 h)
- [ ] Correction de biais API→local : régression de l'écart (mesure − API) selon l'heure et les variables de l'API : vent, nuages, rayonnement, humidité (2,5 h)
- [ ] Évaluation : MAE de l'API brute vs de l'API corrigée ; modèles **entraînés sur le Pi 5** et sauvegardés en `modele_pluie.pkl` et `modele_biais.pkl` (1 h)

## B7. Streamlit (Python, sur le Raspberry Pi 5) : page « Temps réel » : 5 h (J9 → J10)
- [ ] Mesures en direct (rafraîchissement de 30 s), état de la station, batterie (1,5 h)
- [ ] Historique avec choix de la période (1 h)
- [ ] Comparaison mesures / API brute / API corrigée (1,5 h)
- [ ] Bandeau **alerte pluie** + création de l'application commune (navigation multipage) (1 h)

## B8. Rapport : 5 h (J10)
- [ ] Section PCB : schéma, routage, tests (1,5 h)
- [ ] Section serveur et données : MQTT, stockage, API, nettoyage (1,5 h)
- [ ] Section classification et biais : méthode, résultats (2 h)

**Total : 8 + 4 + 6 + 5 + 5 + 8 + 5 + 5 = 46 h**

---

## Tâches communes (avec Kaoutar, comptées pour les deux)
- [ ] **J1** : cahier des charges, format JSON, topics MQTT (`CONTRAT_INTERFACE.md`), création des dépôts
- [ ] **J8** : montage final dans le boîtier, installation dehors, début de la collecte de données
- [ ] **J10** : intégration du dashboard, résultats, rapport final, répétition de la soutenance

## Planning
| Jour | Aya |
|---|---|
| J1 | **Ensemble** : cahier des charges, JSON, MQTT, dépôts Git |
| J2 | Schéma du PCB (B1) |
| J3 | Routage du PCB → **commande** ou gravure (B1) |
| J4 | Broker + stockage, réception des messages de l'ESP32 (B3) |
| J5 | API Open-Meteo + limitation des requêtes (B4) |
| J6 | Nettoyage des données + tendance de pression (B5) |
| J7 | Soudure du PCB + tests (B2) |
| J8 | **Ensemble** : montage final, installation dehors, collecte |
| J9 | Classification + correction de biais + page Streamlit (B6, B7) |
| J10 | **Ensemble** : intégration, rapport, répétition |
