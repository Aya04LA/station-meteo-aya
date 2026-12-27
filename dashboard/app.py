# ==================================================
# B7 : APPLICATION STREAMLIT COMMUNE (Raspberry Pi 5)
# Navigation multipage :
#   - Temps reel (Aya)       : pages/temps_reel.py
#   - Previsions IA (Kaoutar): pages/previsions_ia.py (copie depuis le depot de Kaoutar)
#
# Lancement sur le Pi :
#   source ~/meteo/.venv/bin/activate
#   streamlit run app.py --server.address 0.0.0.0 --server.port 8501
# Puis ouvrir http://<ip-du-pi>:8501 depuis le PC (reseau local uniquement).
# ==================================================

from pathlib import Path

import streamlit as st

st.set_page_config(page_title="Station météo ISMAGI", page_icon="🌦️", layout="wide")

ICI = Path(__file__).resolve().parent
pages = [st.Page(str(ICI / "pages" / "temps_reel.py"), title="Temps réel", icon="📡", default=True)]
if (ICI / "pages" / "previsions_ia.py").exists():
    pages.append(st.Page(str(ICI / "pages" / "previsions_ia.py"), title="Prévisions IA", icon="🔮"))

st.sidebar.markdown("**Station météo locale**  \nSujet 15 : Kaoutar et Aya  \nISMAGI CI3 IA")
st.navigation(pages).run()
