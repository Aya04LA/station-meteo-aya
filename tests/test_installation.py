"""Scripts du Raspberry Pi, avec de fausses commandes systeme : rien n'est installe sur cette machine."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SERVEUR = Path(__file__).parents[1] / "serveur"


@pytest.fixture
def pi(tmp_path):
    outils, maison = tmp_path / "bin", tmp_path / "home"
    outils.mkdir()
    (maison / "meteo" / "donnees").mkdir(parents=True)
    depot = maison / "meteo" / "station-meteo-aya"
    shutil.copytree(SERVEUR, depot / "serveur")
    etc = tmp_path / "etc"
    etc.mkdir()
    for nom, corps in {
        "sudo": 'if [ "$1" = tee ]; then cat > "$ETC/$(basename "$2")"; elif [ "$1" = grep ]; then shift; '
                'a=("$@"); a[-1]="$ETC/$(basename "${a[-1]}")"; grep "${a[@]}"; fi',
        "crontab": 'if [ "$1" = -l ]; then [ -f "$ETC/crontab" ] && cat "$ETC/crontab"; else cat > "$ETC/crontab.new"; '
                   'mv "$ETC/crontab.new" "$ETC/crontab"; fi',
        "systemctl": "true", "hostname": "echo 192.168.1.20", "python3": "true",
    }.items():
        (outils / nom).write_text(f"#!/bin/bash\n{corps}\n")
        (outils / nom).chmod(0o755)
    (maison / "meteo" / ".venv" / "bin").mkdir(parents=True)
    pip = maison / "meteo" / ".venv" / "bin" / "pip"
    pip.write_text("#!/bin/bash\n")
    pip.chmod(0o755)
    env = {**os.environ, "HOME": str(maison), "ETC": str(etc), "USER": "aya", "PATH": f"{outils}:{os.environ['PATH']}"}

    def lancer(script):
        r = subprocess.run(["bash", str(depot / "serveur" / script)], env=env, capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
        return r.stdout
    return lancer, etc, maison


@pytest.mark.parametrize("avant", [None, "", "15 3 * * * autre_tache\n"])
def test_sauvegarde_programmee_une_seule_fois(pi, avant):
    lancer, etc, _ = pi
    if avant is not None:
        (etc / "crontab").write_text(avant)
    for _ in range(2):
        lancer("installer_services.sh")
        lignes = (etc / "crontab").read_text().splitlines()
        assert sum("sauvegarde_csv.sh" in l for l in lignes) == 1
        assert ("15 3 * * * autre_tache" in lignes) == bool(avant)


def test_services_et_mot_de_passe_protege(pi):
    lancer, etc, maison = pi
    env = maison / "meteo" / "station-meteo-aya" / "serveur" / ".env"
    env.write_text("MQTT_PASSWORD=x\n")
    env.chmod(0o644)
    lancer("installer_services.sh")
    assert env.stat().st_mode & 0o777 == 0o600
    service = (etc / "meteo-collecte.service").read_text()
    assert "RestartPreventExitStatus=78" in service and "User=aya" in service


def test_reinstaller_ne_rouvre_pas_un_broker_securise(pi):
    lancer, etc, _ = pi
    lancer("installer_rpi5.sh")
    assert "allow_anonymous true" in (etc / "local.conf").read_text()
    securise = "listener 1883 0.0.0.0\nallow_anonymous false\npassword_file /etc/mosquitto/passwd\n"
    (etc / "local.conf").write_text(securise)
    lancer("installer_rpi5.sh")
    assert (etc / "local.conf").read_text() == securise


def test_sauvegarde_garde_14_archives(pi):
    lancer, _, maison = pi
    (maison / "meteo" / "donnees" / "mesures.csv").write_text("a\n")
    archives = maison / "meteo" / "sauvegardes"
    archives.mkdir()
    for j in range(1, 21):
        (archives / f"donnees_2026-01-{j:02}.tar.gz").touch()
    lancer("sauvegarde_csv.sh")
    noms = sorted(p.name for p in archives.iterdir())
    assert len(noms) == 14 and noms[0] == "donnees_2026-01-08.tar.gz"
    assert "mesures.csv" in subprocess.run(["tar", "-tzf", str(archives / noms[-1])], capture_output=True, text=True).stdout
