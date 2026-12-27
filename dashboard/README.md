# dashboard (Streamlit, Raspberry Pi 5)

Application commune multipage (tâche B7) :
- `app.py` : navigation, titre ;
- `pages/temps_reel.py` (Aya) : mesures en direct (toutes les 30 s), état en ligne ou hors ligne, batterie, historique avec choix de la période, comparaison mesures / API brute / API corrigée, bandeau d'alerte pluie ;
- `pages/previsions_ia.py` (Kaoutar) : lien créé par `serveur/installer_services.sh` vers le dépôt de Kaoutar.

Lancement à la main : `~/meteo/.venv/bin/streamlit run app.py --server.address 0.0.0.0`, puis ouvrir `http://<ip-du-pi>:8501` sur le PC. Il faut Streamlit 1.36 ou plus récent (installé par `installer_rpi5.sh`).
