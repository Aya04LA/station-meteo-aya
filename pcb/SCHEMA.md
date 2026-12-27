# PCB de la station : schéma électrique, nomenclature et règles de routage (B1)

Carte porteuse **60 × 80 mm** pour l'ESP32 DevKit V1 (30 broches), montée dans le boîtier imprimé (pièce 08). Le brochage suit `CONTRAT_INTERFACE.md` §5.

> Ce document donne le schéma complet et les règles de routage. **Le dessin du PCB lui-même est à faire dans KiCad ou EasyEDA** (tâche B1). Si la commande n'est pas possible à J3, la même carte se câble sur une **plaque à pastilles** de 60 × 80 mm (voir la fin du document).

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
| `LDR` | GPIO 34 (ADC1_CH6) | LDR vers +3V3, R2 (10 kΩ) vers GND. Plus de lumière = tension plus haute (`LDR_INVERSEE 0`) |
| `PLUIE_AO` | GPIO 35 (ADC1_CH7) | J4.3 |
| `PLUIE_DO` | GPIO 27 (RTC_GPIO17) | J4.4. LOW = mouillé |
| `PLUIE_VCC` | GPIO 32 | J4.1 (le LM393 consomme environ 5 mA, une GPIO suffit) |
| `VBAT_MES` | GPIO 33 (ADC1_CH5) | point milieu de R3/R4 (100 k/100 k) + C1 100 nF |
| `BUZZER` | GPIO 25 | buzzer actif 3,3 V |
| `LED` | GPIO 26 | R5 220 Ω + LED rouge 5 mm |
| `+3V3` | 3V3 | J2.1, J3.1, R1, LDR, condensateur C2 (10 µF) près des connecteurs |
| `GND` | GND (2 broches) | plan de masse en face inférieure |
| `VIN` | VIN (5 V) | J1 (alimentation : USB 5 V ou batterie Li-ion + module de charge TP4056 avec sortie 5 V) |

Seules des entrées **ADC1** sont utilisées : l'ADC2 ne fonctionne pas quand le Wi-Fi est actif. GPIO 34 et 35 sont des entrées seules : il ne faut pas y mettre de résistance de tirage interne.

## 2. Connecteurs (JST-XH 2,54 mm, tous sur le bord bas, côté presse-étoupes)

| Repère | Broches | Câble | Vers |
|---|---|---|---|
| J1 | 2 : VIN, GND | 2 fils | alimentation 5 V |
| J2 | 4 : 3V3, GND, SDA, SCL | câble 4 fils | BMP280 dans l'abri |
| J3 | 3 : 3V3, DATA, GND | câble 3 fils | DHT22 / DHT11 dans l'abri |
| J4 | 4 : VCC, GND, AO, DO | 4 fils Dupont | module LM393, **dans le boîtier** (la plaque FC-37 lui est reliée par la paire marron du câble Ethernet) |
| J5 | 2 : LDR, LDR | 2 fils | LDR dans le chapeau (01) ; R2 reste sur le PCB |
| J6 | 2 : VBAT, GND | 2 fils | batterie (mesure de tension) |

Câble vers l'abri : **un seul câble Ethernet de 8 fils**. Code couleur et jonctions : [GUIDE_MONTAGE.md](../GUIDE_MONTAGE.md#câblage). Avec ce câble, le 3V3 et le GND arrivent par J2 seulement, et J3.1, J3.3 et J5.1 restent vides.

## 3. Nomenclature (BOM)

| Repère | Désignation | Qté | Remarque |
|---|---|---|---|
| U1 | ESP32 DevKit V1 30 broches | 1 | sur 2 barrettes femelles 1 × 15 au pas de 2,54 mm, entraxe 25,4 mm (à vérifier sur votre carte : certaines font 22,86 mm) |
| R1, R2 | Résistance 10 kΩ 1/4 W | 2 | pull-up DHT, pont LDR |
| R3, R4 | Résistance 100 kΩ 1 % | 2 | pont de mesure batterie |
| R5 | Résistance 220 Ω | 1 | LED |
| C1 | Condensateur céramique 100 nF | 1 | filtre ADC batterie |
| C2 | Condensateur électrolytique 10 µF 16 V | 1 | découplage 3,3 V capteurs |
| D1 | LED rouge 5 mm | 1 | alerte |
| BZ1 | Buzzer actif 3,3-5 V | 1 | alerte |
| J1, J5, J6 | Embase JST-XH 2 broches | 3 | |
| J3 | Embase JST-XH 3 broches | 1 | |
| J2, J4 | Embase JST-XH 4 broches | 2 | |
| — | Barrette femelle 1 × 15 | 2 | support de l'ESP32 |
| — | Entretoises M3 × 10 mm + vis M3 | 4 | fixation dans le boîtier |

## 4. Règles de routage

- Contour **60 × 80 mm**, coins arrondis R3. **4 trous Ø3,2 mm** à 3,5 mm des bords, entraxe **53 × 73 mm**.
- 2 couches, cuivre 35 µm. Pistes signal **0,4 mm**, alimentation 3V3/VIN **0,8 mm**. Isolement 0,3 mm.
- **Plan de masse** en face inférieure, relié à GND par plusieurs vias.
- L'antenne de l'ESP32 (le bout de la carte, côté opposé à l'USB) **dépasse du bord haut ou se trouve au-dessus d'une zone sans cuivre** : pas de plan de masse sous l'antenne.
- Connecteurs J1 à J6 alignés sur le **bord bas** (vers les presse-étoupes du boîtier). Le port USB de l'ESP32 reste accessible.
- Hauteur maximale **25 mm** au-dessus du PCB (ESP32 sur barrettes ≈ 20 mm).
- R3/R4/C1 près de GPIO 33 ; R2 près de GPIO 34 ; pistes analogiques courtes et éloignées de l'antenne.
- Sérigraphie : nom de chaque connecteur et de chaque broche, « Station météo ISMAGI v1 ».
- Contrôle DRC, puis export Gerber + fichier de perçage, et commande (JLCPCB, PCBWay ou fablab) **au plus tard à J3**.

## 5. Variante plaque à pastilles (si le PCB n'arrive pas à temps)

Découper une plaque à pastilles en 60 × 80 mm et percer les 4 trous Ø3,2 aux mêmes cotes. Souder les 2 barrettes femelles, puis faire les liaisons du tableau §1 avec du fil rigide 0,5 mm. Les connecteurs restent sur le bord bas. Le boîtier imprimé n'a pas besoin de modification.

## 6. Tests électriques (B2)

1. Sans l'ESP32 : continuité de chaque net, **aucun court-circuit 3V3/GND ni VIN/GND** (multimètre).
2. ESP32 en place, alimenté par l'USB : 3,3 V sur J2.1, J3.1 ; 5 V sur J1.
3. Scan I²C (exemple `i2c_scanner`) : le BMP280 répond en **0x76** (ou 0x77).
4. Moniteur série du firmware de Kaoutar (`MODE_VEILLE 0`) : toutes les valeurs s'affichent, pas de `nan`.
5. Plaque de pluie mouillée : AO baisse, DO passe à LOW, la LED et le buzzer réagissent.
