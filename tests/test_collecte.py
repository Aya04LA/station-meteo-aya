"""B3 : validation des messages. Le broker est ouvert pendant les essais : tout peut arriver."""
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import collecte_edge as ce
import parametres as P
from lecture import lire_csv


def iso(**decalage):
    return (datetime.now(timezone.utc) + timedelta(**decalage)).strftime("%Y-%m-%dT%H:%M:%SZ")


def message(**plus):
    m = {"station_id": "meteo-01", "ts": iso(), "seq": 1, "temp_c": 14.6, "hum_pct": 71.2, "press_hpa": 1012.4,
         "temp_bmp_c": 14.9, "lum_brut": 2875, "lum_pct": 70.2, "pluie_brut": 3610, "pluie": False,
         "batt_v": 3.94, "rssi_dbm": -67, "fw": "1.0.0"}
    m.update(plus)
    return m


def ligne(**plus):
    valeurs, alertes = ce.valider(message(**plus))
    return (None if valeurs is None else dict(zip(P.ENTETE_MESURES, valeurs))), alertes


@pytest.fixture(autouse=True)
def memoire_vide():
    ce.recus.clear()


def test_message_du_contrat():
    l, alertes = ligne()
    assert alertes == []
    assert (l["seq"], l["Temperature"], l["Pluie"], l["Pluie_brut"], l["RSSI"]) == (1, 14.6, 0, 3610, -67)


@pytest.mark.parametrize("champ, valeur, colonne", [
    ("temp_c", 80, "Temperature"), ("temp_c", "14", "Temperature"), ("temp_c", True, "Temperature"),
    ("temp_c", float("nan"), "Temperature"), ("press_hpa", 10 ** 400, "Pression"), ("hum_pct", None, "Humidite"),
    ("pluie", None, "Pluie"), ("pluie", "non", "Pluie"), ("pluie", 1, "Pluie"),
    ("pluie_brut", 10 ** 30, "Pluie_brut"), ("pluie_brut", True, "Pluie_brut")])
def test_valeur_invalide_case_vide_mais_le_reste_est_garde(champ, valeur, colonne):
    l, _ = ligne(**{champ: valeur})
    assert l[colonne] is None
    assert sum(v is None for v in l.values()) == 1


@pytest.mark.parametrize("plus", [{"station_id": "autre"}, {"station_id": ["meteo-01"]}, {"station_id": None},
                                  {"seq": "1"}, {"seq": -1}, {"seq": True}, {"seq": 1.5}, {"seq": 10 ** 50}])
def test_message_rejete(plus):
    assert ligne(**plus)[0] is None


@pytest.mark.parametrize("m", [[], "x", 3, None, {}, {"seq": 1, "pluie": False}])
def test_pas_un_message(m):
    assert ce.valider(m)[0] is None


def test_fuseau_horaire_converti_en_utc():
    t = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(hours=2)
    l, _ = ligne(ts=t.astimezone(timezone(timedelta(hours=1))).isoformat())
    assert l["Date_Heure"] == t.strftime("%Y-%m-%dT%H:%M:%SZ")
    l, _ = ligne(ts=t.replace(tzinfo=None).isoformat(), seq=2)          # sans fuseau : UTC
    assert l["Date_Heure"] == t.strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.mark.parametrize("ts", [iso(hours=10), iso(days=-3), "2026-13-45", "", 12, "0001-01-01T00:00:00+14:00", None])
def test_horodatage_impossible_remplace_par_l_heure_de_reception(ts):
    l, alertes = ligne(ts=ts)
    recu = datetime.fromisoformat(l["Date_Heure"].replace("Z", "+00:00"))
    assert abs(datetime.now(timezone.utc) - recu) < timedelta(seconds=5)
    assert bool(alertes) == (ts is not None)


def test_doublons():
    t1, t2 = iso(minutes=-10), iso(minutes=-5)
    assert ligne(seq=7, ts=t1)[0]
    assert ligne(seq=8, ts=t2)[0]
    assert ligne(seq=7, ts=t1)[0] is None, "un doublon en retard est aussi un doublon"
    assert ligne(seq=7, ts=iso())[0], "seq repart apres un redemarrage de l'ESP32 : vraie mesure"
    assert ligne(seq=9, ts=None)[0]
    assert ligne(seq=9, ts=None)[0] is None


@pytest.fixture
def collecteur(dossier):
    ce.fichier = None
    ce.ouvrir_csv()
    yield lambda texte: ce.on_message(None, None, SimpleNamespace(
        topic=P.TOPIC_MESURES, retain=False, payload=texte if isinstance(texte, bytes) else texte.encode()))
    if ce.fichier is not None:
        ce.fichier.close()
        ce.fichier = None


@pytest.mark.parametrize("hostile", ["", "{", "[" * 100000, "1" * 5000, b"\xff\xfe", "null",
                                     '{"seq": ' + "9" * 5000 + "}", '{"station_id": {}, "seq": [], "pluie": {}}'])
def test_un_message_hostile_n_arrete_pas_la_collecte(collecteur, hostile):
    collecteur(hostile)
    collecteur(json.dumps(message()))
    assert len(lire_csv(P.CSV_MESURES)) == 1


def test_coupure_pendant_l_ecriture(dossier):
    P.CSV_MESURES.write_text(",".join(P.ENTETE_MESURES) + "\n2026-12-22T10:00:00Z,1,14.6,70,1012,14,50,3600,0,3.9,-60\n"
                             "2026-12-22T10:05:00Z,2,1", encoding="utf-8")
    ce.fichier = None
    ce.ouvrir_csv()
    assert ce.enregistrer(ce.valider(message(seq=3))[0])
    ce.fichier.close()
    ce.fichier = None
    df = lire_csv(P.CSV_MESURES)
    assert df["seq"].tolist() == [1, 3]
    assert df["Temperature"].tolist() == [14.6, 14.6], "le '1' coupe de 14.6 ne doit pas rester"


def test_carte_sd_pleine(collecteur, monkeypatch, capsys):
    class Plein:
        def writerow(self, _):
            raise OSError(28, "No space left on device")
    monkeypatch.setattr(ce, "writer", Plein())
    collecteur(json.dumps(message(seq=1)))
    assert "MESURE PERDUE" in capsys.readouterr().out
    collecteur(json.dumps(message(seq=2)))                    # la place est revenue
    assert lire_csv(P.CSV_MESURES)["seq"].tolist() == [2]


@pytest.mark.parametrize("periode, seuil", [(5, 0.3), (99999, 0.3), (300, 0), (300, 1.5)])
def test_config_dangereuse_refusee(periode, seuil):
    with pytest.raises(SystemExit):
        ce.publier_config(periode, seuil)
