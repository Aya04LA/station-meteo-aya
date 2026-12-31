"""De bout en bout : vrai broker Mosquitto (avec les droits de acl.example), faux ESP32, vrais scripts."""
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

RACINE = Path(__file__).parents[1]
P_ = "ismagi/ci3ia/kaoutar-aya/station"
MOSQUITTO = shutil.which("mosquitto") or (os.path.exists("/usr/sbin/mosquitto") and "/usr/sbin/mosquitto") or None
pytestmark = pytest.mark.skipif(not MOSQUITTO, reason="mosquitto n'est pas installe")


def attendre(condition, secondes=25):
    fin = time.time() + secondes
    while time.time() < fin:
        if condition():
            return True
        time.sleep(0.1)
    return False


@pytest.fixture
def broker(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    passwd = tmp_path / "passwd"
    passwd.touch()
    passwd.chmod(0o600)
    for u in ("meteo01", "serveur", "superviseur"):
        subprocess.run(["mosquitto_passwd", "-b", str(passwd), u, "mdp-" + u], check=True, capture_output=True)
    shutil.copy(RACINE / "serveur" / "mosquitto" / "acl.example", tmp_path / "acl")
    (tmp_path / "acl").chmod(0o600)
    conf = tmp_path / "m.conf"
    conf.write_text(f"listener {port} 127.0.0.1\nallow_anonymous false\npassword_file {passwd}\nacl_file {tmp_path / 'acl'}\n"
                    + ("user root\n" if os.geteuid() == 0 else ""))
    p = subprocess.Popen([MOSQUITTO, "-c", str(conf)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def pret():
        with socket.socket() as s:
            return s.connect_ex(("127.0.0.1", port)) == 0
    assert attendre(pret)
    yield port
    p.terminate()
    p.wait()


def environnement(port, dossier, utilisateur="serveur", mdp=None):
    return {**os.environ, "METEO_DIR": str(dossier), "METEO_ENV": os.devnull, "MQTT_HOST": "127.0.0.1",
            "MQTT_PORT": str(port), "MQTT_USER": utilisateur, "MQTT_PASSWORD": mdp or "mdp-" + utilisateur}


def publier(port, sujet, texte, utilisateur="meteo01"):
    subprocess.run(["mosquitto_pub", "-p", str(port), "-u", utilisateur, "-P", "mdp-" + utilisateur, "-q", "1",
                    "-t", f"{P_}/{sujet}", "-m", texte], check=True, timeout=10)


def test_mesure_jusqu_a_la_prevision(broker, tmp_path):
    env, journal = environnement(broker, tmp_path), tmp_path / "journal"
    csv = tmp_path / "donnees" / "mesures.csv"
    with open(journal, "w") as j:
        scripts = [subprocess.Popen([sys.executable, "-u", str(RACINE / s)], env=env, stdout=j, stderr=j)
                   for s in ("serveur/collecte_edge.py", "ia-classification/inference_edge.py")]
    try:
        assert attendre(lambda: journal.read_text().count("Connexion MQTT reussie") == 2), journal.read_text()
        m = {"station_id": "meteo-01", "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "seq": 1,
             "temp_c": 14.6, "hum_pct": 71.2, "press_hpa": 1012.4, "pluie": None}
        publier(broker, "mesures", "[" * 50000)
        publier(broker, "mesures", json.dumps({**m, "seq": 99}), "superviseur")      # lecture seule : refuse par l'ACL
        publier(broker, "mesures", json.dumps(m))
        assert attendre(lambda: csv.exists() and ",1,14.6,71.2,1012.4," in csv.read_text()), journal.read_text()
        r = subprocess.run(["mosquitto_sub", "-p", str(broker), "-u", "superviseur", "-P", "mdp-superviseur",
                            "-t", f"{P_}/prevision/pluie", "-C", "1", "-W", "20"], capture_output=True, text=True)
        assert json.loads(r.stdout)["proba_pluie_3h"] is None
        assert ",99," not in csv.read_text() and len(csv.read_text().splitlines()) == 2
        assert all(s.poll() is None for s in scripts)
    finally:
        for s in scripts:
            s.terminate()
            s.wait()


@pytest.mark.parametrize("commande", [["serveur/collecte_edge.py"], ["ia-classification/inference_edge.py"],
                                      ["serveur/collecte_edge.py", "--config", "300", "0.35"]])
def test_mauvais_mot_de_passe_se_voit(broker, tmp_path, commande):
    r = subprocess.run([sys.executable, str(RACINE / commande[0]), *commande[1:]], capture_output=True, text=True,
                       env=environnement(broker, tmp_path, mdp="faux"), timeout=40)
    assert r.returncode == (1 if "--config" in commande else 78), r.stdout + r.stderr
    assert "Traceback" not in r.stderr


def test_config_publiee(broker, tmp_path):
    subprocess.run([sys.executable, str(RACINE / "serveur/collecte_edge.py"), "--config", "300", "0.35"],
                   env=environnement(broker, tmp_path), check=True, timeout=30)
    r = subprocess.run(["mosquitto_sub", "-p", str(broker), "-u", "meteo01", "-P", "mdp-meteo01", "-t", f"{P_}/config",
                        "-C", "1", "-W", "10"], capture_output=True, text=True)
    assert json.loads(r.stdout) == {"periode_s": 300, "seuil_pluie": 0.35}


def test_demonstration_sans_materiel(tmp_path):
    copie = tmp_path / "depot"
    shutil.copytree(RACINE, copie, ignore=shutil.ignore_patterns(".git", "pcb", "donnees_demo", "__pycache__"))
    r = subprocess.run([sys.executable, str(copie / "demo" / "lancer_demo.py"), "--sans-page"], capture_output=True,
                       text=True, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "'proba_pluie_3h': 0." in r.stdout
