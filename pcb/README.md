# pcb

Tâches B1 et B2. Le schéma complet, la nomenclature, les connecteurs, les règles de routage, la variante plaque à pastilles et les tests électriques sont dans **[SCHEMA.md](SCHEMA.md)**.

Carte 60 × 80 mm, 4 trous Ø3,2 à 53 × 73 mm, connecteurs JST-XH sur le bord bas. Brochage : `CONTRAT_INTERFACE.md` §5.
Le PCB (**v2**) est **routé et vérifié** : contrôle DRC du générateur, relecture des Gerber écrits, et DRC de KiCad 8 sans erreur électrique. Il n'a pas encore été fabriqué. ⚠️ La v1 avait un court-circuit : ne pas la commander (voir [SCHEMA.md §4](SCHEMA.md#4-routage-vérification-et-commande)).

| Dossier | Contenu |
|---|---|
| [`fabrication/`](fabrication/) | `station_meteo_gerbers.zip` à envoyer au fabricant, et les fichiers Gerber + perçage un par un |
| [`kicad/`](kicad/) | projet KiCad 8 (`.kicad_pcb` + `.kicad_pro`) pour modifier la carte |
| [`apercus/`](apercus/) | faces avant et arrière, carte nue et carte équipée en 3D |
| [`generateur/`](generateur/) | scripts Python qui décrivent la carte, la vérifient et produisent tous les fichiers |

Avant de commander, vérifiez que votre ESP32 a 30 broches et mesurez l'écart entre ses 2 rangées (25,4 ou 22,86 mm) : voir [SCHEMA.md §4](SCHEMA.md#4-routage-vérification-et-commande).

![PCB routé](apercus/pcb_route_faces.png)
