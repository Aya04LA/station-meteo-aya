# Station météo locale : volet B (Aya)

Projet IoT, sujet 15 : *Station météo locale et prévision à court terme* (binôme Aya et Kaoutar).
Ce dépôt contient **ma moitié du projet** : PCB, serveur Raspberry Pi, données, classification de la pluie et correction de biais. Le boîtier 3D, le firmware et la prévision sont dans le dépôt de Kaoutar : [K40ut4r/station-meteo-kaoutar](https://github.com/K40ut4r/station-meteo-kaoutar).

## 👥 Un projet commun : Kaoutar et Aya

Ce projet est réalisé **à deux** par **Kaoutar** et **Aya** (ISMAGI, CI3 IA, encadrant : Pr Moussa Abdillah). La station complète a besoin **des deux dépôts** :

| Dépôt | Autrice | Contenu |
|---|---|---|
| [**K40ut4r/station-meteo-kaoutar**](https://github.com/K40ut4r/station-meteo-kaoutar) | Kaoutar ([@K40ut4r](https://github.com/K40ut4r)) | boîtier 3D, firmware ESP32 (C++), prévision T/P à 1-3 h, page « Prévisions IA » |
| [**Aya04LA/station-meteo-aya**](https://github.com/Aya04LA/station-meteo-aya) | Aya ([@Aya04LA](https://github.com/Aya04LA)) | PCB, serveur Raspberry Pi 5, collecte MQTT, Open-Meteo, IA pluie et biais, dashboard |

Fichiers communs, identiques dans les deux dépôts :
- 🛠️ **[GUIDE_MONTAGE.md](GUIDE_MONTAGE.md)** : architecture (où placer chaque appareil), câblage, montage, collecte des données, puis ordre d'exécution des codes jusqu'aux résultats.
- 🔌 **[CONTRAT_INTERFACE.md](CONTRAT_INTERFACE.md)** : brochage, topics MQTT, format JSON et CSV.

![Architecture du site](docs/montage/01_architecture_site.svg)

**Langages et matériel :** Python 3 sur le **Raspberry Pi 5** (Raspberry Pi OS 64 bits) : broker Mosquitto, collecte CSV, apprentissage et inférence en local (Edge AI). L'ESP32 est programmé en C++ par Kaoutar.

| Dossier | Contenu |
|---|---|
| `pcb/` | PCB routé : Gerber à commander, projet KiCad 8, images, scripts de génération |
| `serveur/` | `installer_rpi5.sh`, Mosquitto (config, ACL), `collecte_edge.py` (MQTT → CSV), client Open-Meteo avec cache |
| `donnees/` | Nettoyage, alignement mesures/API, tendance de pression |
| `ia-classification/` | Classification pluie/non (Δp) + correction de biais API→local (scikit-learn, modèles `.pkl`) |
| `dashboard/` | Application Streamlit multipage + page « Temps réel » |
| `rapport/` | Mes sections du rapport |
| `docs/montage/` | Schémas du guide de montage (site, capteurs, câblage, flux des données) |

- Tâches et planning : [TACHES.md](TACHES.md) (46 h)
- Format JSON, topics MQTT, brochage, cotes du PCB : [CONTRAT_INTERFACE.md](CONTRAT_INTERFACE.md) (commun aux deux dépôts)

## Contrainte mécanique du PCB (imposée par le boîtier imprimé)
PCB **60 × 80 mm**, 4 trous **Ø3,2 à entraxe 53 × 73 mm**, composants ≤ 25 mm de haut, connecteurs sur le bord bas.

## Sécurité
`serveur/.env` (mots de passe MQTT, base de données) n'est **jamais** publié. Copier `.env.example` en `.env` et le remplir localement. L'API Open-Meteo est publique, en lecture seule, et limitée à 1 requête toutes les 15 min.

## État du projet (26/12/2026)

| Partie | État |
|---|---|
| PCB | ✅ routé et vérifié (DRC sans erreur) : Gerber dans [pcb/fabrication/](pcb/fabrication/), KiCad dans [pcb/kicad/](pcb/kicad/) ; à commander à J3 |
| Installation du Pi 5 + services systemd | ✅ scripts écrits (`installer_rpi5.sh`, `installer_services.sh`, `securiser.sh`) ; à lancer sur le Pi |
| Collecte MQTT → CSV | ✅ testée : 1 717 messages simulés, 5 types de messages invalides rejetés |
| Client Open-Meteo | ✅ testé avec l'API réelle (2 modèles, cache de 15 min respecté) |
| Nettoyage + Δp | ✅ testé |
| Classification pluie | ✅ entraînée sur 2 ans d'historique : F1 0,28 contre 0,11 pour la règle Δp |
| Correction de biais | ✅ testée sur des données simulées ; à réentraîner après 3 jours de collecte |
| Inférence Edge AI | ✅ testée de bout en bout (broker MQTT + faux ESP32) |
| Dashboard Streamlit | ✅ testé (pages Temps réel et Prévisions IA) |
| Rapport | 📝 brouillon : [rapport/rapport_aya.md](rapport/rapport_aya.md) |
