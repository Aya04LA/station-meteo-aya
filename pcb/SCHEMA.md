# PCB de la station : schéma électrique, nomenclature et règles de routage (B1)

Carte porteuse **60 × 80 mm** pour l'ESP32 DevKit V1 (30 broches), montée dans le boîtier imprimé (pièce 08). Le brochage suit `CONTRAT_INTERFACE.md` §5.

> **Le PCB est routé** et prêt à commander : fichiers Gerber dans [`fabrication/`](fabrication/), projet KiCad 8 dans [`kicad/`](kicad/), images dans [`apercus/`](apercus/). Voir le §4 pour la commande. Si la commande n'est pas possible à J3, la même carte se câble sur une **plaque à pastilles** de 60 × 80 mm (voir la fin du document).

![PCB routé, face avant et face arrière](apercus/pcb_route_faces.png)

## 1. Schéma électrique (liste des connexions)

```
                    +3V3 (broche 3V3 de l'ESP32)
                     │
      ┌──────────────┼───────────────┬──────────────┬─────────────┐
      │              │               │              │             │
   [R1 10k]        J2.1            J3.1           [LDR]          │
      │            (VCC BMP)     (VCC DHT)          │             │
GPIO4 ┴──────────── J3.2 (DATA DHT)               GPIO34 ──┬──── │
                                                           │
GPIO21 ─── J2.3 (SDA)      GPIO22 ─── J2.4 (SCL)        [R2 10k]
                                                           │
                                                          GND

GPIO32 ─── J4.1 (VCC du module LM393 : alimenté seulement pendant la mesure)
GPIO35 ─── J4.3 (AO)       GPIO27 ─── J4.4 (DO, réveil ext0)

VBAT ──[R3 100k]──┬──[R4 100k]── GND        GPIO33 ── point milieu (tension / 2)
                  │
               [C1 100 nF] ── GND

GPIO25 ── buzzer actif (+) ; buzzer (−) ── GND
GPIO26 ──[R5 220 Ω]── LED (anode) ; LED (cathode) ── GND
```

| Net | Broche ESP32 | Composants reliés |
|---|---|---|
| `DHT_DATA` | GPIO 4 | J3.2 + R1 (10 kΩ) vers +3V3 |
| `SDA` | GPIO 21 | J2.3 (le module GY-BMP280 a déjà ses résistances de rappel) |
| `SCL` | GPIO 22 | J2.4 |
| `LDR` | GPIO 34 (ADC1_CH6) | LDR vers +3V3, R2 (10 kΩ) vers GND. Plus de lumière = tension plus haute (`LDR_INVERSEE 0`). Dehors, une LDR descend sous 1 kΩ : avec 10 kΩ, la mesure plafonne en plein jour. Essayer **1 kΩ** pour R2 à l'étalonnage |
| `PLUIE_AO` | GPIO 35 (ADC1_CH7) | J4.3 |
| `PLUIE_DO` | GPIO 27 (RTC_GPIO17) | J4.4. LOW = mouillé |
| `PLUIE_VCC` | GPIO 32 | J4.1 (le LM393 consomme environ 5 mA, une GPIO suffit) |
| `VBAT_MES` | GPIO 33 (ADC1_CH5) | point milieu de R3/R4 (100 k/100 k) + C1 100 nF |
| `BUZZER` | GPIO 25 | buzzer actif 3,3 V, branché **directement** sur la GPIO : choisir un modèle de **20 mA au plus** (à vérifier sur sa fiche), sinon ajouter un transistor |
| `LED` | GPIO 26 | R5 220 Ω + LED rouge 5 mm |
| `+3V3` | 3V3 | J2.1, J3.1, R1, LDR, condensateur C2 (10 µF) près des connecteurs |
| `GND` | GND (2 broches) | plan de masse en face inférieure |
| `VIN` | VIN (5 V) | J1 (alimentation **5 V** : USB, ou batterie avec un module élévateur, voir §2 bis) |

Seules des entrées **ADC1** sont utilisées : l'ADC2 ne fonctionne pas quand le Wi-Fi est actif. GPIO 34 et 35 sont des entrées seules : il ne faut pas y mettre de résistance de tirage interne.

## 2. Connecteurs (JST-XH 2,5 mm)

| Repère | Broches | Câble | Vers |
|---|---|---|---|
| J1 | 2 : VIN, GND | 2 fils | alimentation 5 V |
| J2 | 4 : 3V3, GND, SDA, SCL | câble 4 fils | BMP280 dans l'abri |
| J3 | 3 : 3V3, DATA, GND | câble 3 fils | DHT22 / DHT11 dans l'abri |
| J4 | 4 : VCC, GND, AO, DO | 4 fils Dupont | module LM393, **dans le boîtier** (la plaque FC-37 lui est reliée par la paire marron du câble Ethernet) |
| J5 | 2 : LDR, LDR | 2 fils | LDR dans le chapeau (01) ; R2 reste sur le PCB |
| J6 | 2 : VBAT, GND | 2 fils | batterie (mesure de tension) |

Sur le PCB, **J4, J5, J2 et J3** sont sur le bord bas, dans cet ordre de gauche à droite, face aux presse-étoupes. **J6 et J1** sont sur une 2ᵉ rangée juste au-dessus : leurs câbles (batterie, module de charge) restent dans le boîtier. **J2 est tourné de 180°** pour éviter des croisements de pistes : sa broche 1 (pastille carrée, point blanc) est **à droite**. La numérotation des broches ne change pas, et la sérigraphie donne le nom de chaque broche.

**J6 et J1 ont le même sens** (+ à gauche). Si les 2 fiches sont interverties, la station ne démarre pas, mais rien n'est à l'envers. Étiquetez-les quand même.

**J4 : suivez les noms, pas l'ordre des broches.** Beaucoup de modules LM393 ont leurs broches dans un autre ordre (VCC, GND, DO, AO). Reliez chaque fil au même nom des deux côtés.

Câble vers l'abri : **un seul câble Ethernet de 8 fils**. Code couleur et jonctions : [GUIDE_MONTAGE.md](../GUIDE_MONTAGE.md#câblage). Avec ce câble, le 3V3 et le GND arrivent par J2 seulement, et J3.1, J3.3 et J5.1 restent vides.

## 2 bis. Batterie (facultatif)

Un module TP4056 **ne donne pas 5 V** : il charge la batterie, et sa sortie suit la tension de la batterie (environ 3 à 4,2 V). Il faut donc, dans cet ordre :

1. une cellule 18650 **avec circuit de protection** ;
2. un module TP4056 **avec protection** (6 pastilles, sorties OUT+ et OUT−) pour la charge ;
3. un **module élévateur (boost) réglé sur 5 V**, vérifié au multimètre **avant** de le brancher sur J1 ;
4. les 2 fils de la batterie vers J6, seulement pour mesurer sa tension.

Le PCB n'a **ni fusible ni protection contre l'inversion**. Une batterie Li-ion ne doit pas rester en plein soleil dans un boîtier fermé, ni charger au-dessus de 45 °C. Sans expérience de ces batteries, préférez l'alimentation USB 5 V.

## 3. Nomenclature (BOM)

| Repère | Désignation | Qté | Remarque |
|---|---|---|---|
| U1 | ESP32 DevKit V1 30 broches | 1 | sur 2 barrettes femelles 1 × 15 au pas de 2,54 mm. Le PCB a **2 rangées de trous à droite** : 25,4 mm ou 22,86 mm d'entraxe |
| R1, R2 | Résistance 10 kΩ 1/4 W | 2 | pull-up DHT, pont LDR |
| R3, R4 | Résistance 100 kΩ 1 % | 2 | pont de mesure batterie |
| R5 | Résistance 220 Ω | 1 | LED |
| C1 | Condensateur céramique 100 nF | 1 | filtre ADC batterie |
| C2 | Condensateur électrolytique 10 µF 16 V | 1 | découplage 3,3 V capteurs |
| D1 | LED rouge 5 mm | 1 | alerte |
| BZ1 | Buzzer actif 3,3-5 V, 20 mA au plus | 1 | alerte |
| J1, J5, J6 | Embase JST-XH 2 broches | 3 | |
| J3 | Embase JST-XH 3 broches | 1 | |
| J2, J4 | Embase JST-XH 4 broches | 2 | |
| — | Barrette femelle 1 × 15 | 2 | support de l'ESP32 |
| — | Entretoises M3 × 10 mm + vis M3 | 4 | fixation dans le boîtier |

## 4. Routage, vérification et commande

### Règles appliquées
- Contour **60 × 80 mm**, coins arrondis R3. **4 trous Ø3,2 mm** à 3,5 mm des bords, entraxe **53 × 73 mm**. Pas de cuivre dans un rayon de 3 mm autour des trous (tête de vis).
- 2 couches, cuivre 35 µm, épaisseur 1,6 mm. Pistes signal **0,4 mm**, VIN et 3V3 **0,8 mm**, VBAT 0,5 mm. Isolement **0,3 mm** minimum.
- Toutes les pistes sont **en face avant**, sauf deux petits passages en face arrière : PLUIE_AO (avec 1 via de 0,4 mm) et la liaison 3V3 vers R1.
- **Plan de masse GND** sur toute la face arrière. Chaque pastille GND (ESP32, connecteurs, R2, R4, C1, C2, D1, BZ1) y est reliée par 4 rayons (thermique), ce qui facilite la soudure.
- **Pas de cuivre sous l'antenne** de l'ESP32 (bande de 6 mm en haut de la carte, sur les 2 faces).
- Rien d'autre que des pistes sous le module ESP32. Le port USB reste accessible par le bas du module.
- Hauteur maximale **22 mm** (ESP32 sur barrettes). Le reste est sous 11 mm.
- Sérigraphie : repère de chaque composant, nom de chaque broche sous les connecteurs, « STATION METEO ISMAGI ».

### Vérification faite (DRC)
Le script `generateur/geo.py` contrôle la carte avant de produire les fichiers :
- isolement : **0,40 mm** au plus serré entre pistes et pastilles, **0,30 mm** avec le plan de masse (règle 0,3 mm) ;
- distance au bord, aux trous de vis et à la zone d'antenne ;
- **continuité de chaque net** (les 15 nets sont d'un seul tenant, plan GND d'un seul morceau) et aucun bout de piste isolé ;
- pas de boîtiers qui se chevauchent, rien sous une tête de vis ou sous l'ESP32.

Ensuite, `generateur/verifier_gerbers.py` **relit les fichiers Gerber et les perçages écrits**, reconstruit le cuivre et recompte les liaisons, sans utiliser le premier script : 15 nets, aucun court-circuit, aucune coupure. Ce contrôle est aussi lancé par les tests du dépôt.

Enfin, la carte a été contrôlée avec **KiCad 8.0.9** (`kicad-cli pcb drc`, plan de masse rempli par KiCad) : **0 erreur d'isolement, 0 liaison manquante**. Il reste des avertissements sans effet électrique : sérigraphie coupée par les pastilles, et bibliothèques d'empreintes absentes de la machine de test. Le cuivre calculé par KiCad est le même que celui de nos Gerber (mêmes morceaux ; écart de 0,001 mm en face avant).

> ⚠️ **N'utilisez pas les Gerber marqués « v1 ».** Dans la v1, les rayons du plan de masse touchaient les broches voisines : 3V3, VIN et VBAT étaient en court-circuit avec GND. Notre contrôle ne comparait pas le plan de masse aux autres nets et n'avait rien signalé. La carte corrigée porte **« v2 2026 »** sur la sérigraphie.

### Avant de commander : 2 choses à vérifier
1. Votre ESP32 a bien **30 broches** (2 × 15), et l'ordre des noms imprimés sur la carte est celui de `GAUCHE` et `DROITE` dans `generateur/carte.py`. Il existe des cartes à 36 ou 38 broches : elles ne vont pas.
2. L'**écart entre les 2 rangées de broches** (d'axe en axe, au pied à coulisse ou à la règle) est de **25,4 mm ou 22,86 mm**. Le PCB accepte les deux : soudez la barrette de droite dans la rangée marquée « 25,4 » ou « 22,9 ».

### Commander (JLCPCB, PCBWay…)
1. Envoyez **`fabrication/station_meteo_gerbers.zip`** tel quel sur le site du fabricant.
2. Options : 2 couches, 60 × 80 mm (détecté), épaisseur 1,6 mm, vernis vert, sérigraphie blanche, cuivre 1 oz, **sans assemblage**. 5 cartes est le minimum habituel.
3. Vérifiez dans l'aperçu du site que la carte ressemble à [`apercus/pcb_route_faces.png`](apercus/pcb_route_faces.png) et porte la marque **v2**, puis commandez **au plus tard à J3**.

### Modifier la carte
- **Dans KiCad 8** : ouvrez `kicad/station_meteo.kicad_pcb`, appuyez sur **B** pour remplir le plan de masse, puis lancez l'Inspecteur → DRC. Les empreintes portent les noms des bibliothèques KiCad standard.
- **Ou par script** : modifiez `generateur/carte.py`, puis lancez dans `generateur/` : `python geo.py` (vérification), `python fab.py ..` (Gerber et zip), `python kicad.py ..` (KiCad) et `python rendu.py ../apercus` (images). Il faut `pip install shapely matplotlib numpy manifold3d`.

![PCB routé et équipé, en 3D](apercus/pcb_route_3d.png)

## 5. Variante plaque à pastilles (si le PCB n'arrive pas à temps)

Découper une plaque à pastilles en 60 × 80 mm et percer les 4 trous Ø3,2 aux mêmes cotes. Souder les 2 barrettes femelles, puis faire les liaisons du tableau §1 avec du fil rigide 0,5 mm. Les connecteurs restent sur le bord bas. Le boîtier imprimé n'a pas besoin de modification.

## 6. Tests électriques (B2)

1. **Dès la réception, sur une carte nue** (rien de soudé), puis après la soudure et sans l'ESP32 : continuité de chaque net, **aucun court-circuit 3V3/GND ni VIN/GND ni VBAT/GND** (multimètre).
2. ESP32 en place, alimenté par l'USB : 3,3 V sur J2.1, J3.1 ; 5 V sur J1.
3. Scan I²C (exemple `i2c_scanner`) : le BMP280 répond en **0x76** (ou 0x77).
4. Moniteur série du firmware de Kaoutar (`MODE_VEILLE 0`) : toutes les valeurs s'affichent, pas de `nan`.
5. Plaque de pluie mouillée : AO baisse, DO passe à LOW, la LED et le buzzer réagissent.
