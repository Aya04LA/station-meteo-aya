# ==================================================
# B7 : PAGE « TEMPS REEL »
#  - mesures en direct (rafraichissement toutes les 30 s), etat de la station, batterie
#  - historique avec choix de la periode
#  - comparaison mesures / API brute / API corrigee
#  - bandeau d'alerte pluie
# ==================================================

import pickle
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import streamlit as st

RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE / "serveur"))
sys.path.insert(0, str(RACINE / "donnees"))
sys.path.insert(0, str(RACINE / "ia-classification"))
import parametres as P  # noqa: E402
import nettoyage  # noqa: E402

PERIODE_ESP32_S = 300


@st.cache_data(ttl=25)
def lire_mesures():
    if not P.CSV_MESURES.exists():
        return None
    df = pd.read_csv(P.CSV_MESURES)
    if df.empty:
        return None
    df["Date_Heure"] = pd.to_datetime(df["Date_Heure"], utc=True)
    return df.set_index("Date_Heure").sort_index()


@st.cache_data(ttl=60)
def lire_previsions_pluie():
    if not P.CSV_PREVISIONS_PLUIE.exists():
        return None
    df = pd.read_csv(P.CSV_PREVISIONS_PLUIE)
    return None if df.empty else df.iloc[-1]


@st.cache_data(ttl=300)
def comparaison_api():
    """Moyennes horaires mesurees, API brute et API corrigee par le modele de biais."""
    if not P.CSV_MESURES.exists() or not P.CSV_API.exists():
        return None
    mesures, _ = nettoyage.nettoyer(nettoyage.charger_mesures())
    h = nettoyage.horaire(mesures).join(nettoyage.charger_api(), how="inner")
    h = h[["Temperature", "API_Temperature", "API_Humidite", "API_Vent",
           "API_Nuages", "API_Rayonnement"]].dropna(subset=["API_Temperature"])
    resultat = pd.DataFrame({"mesure": h["Temperature"], "API brute": h["API_Temperature"]})
    if P.MODELE_BIAIS.exists():
        import entrainer_biais
        with open(P.MODELE_BIAIS, "rb") as f:
            paquet = pickle.load(f)
        X = entrainer_biais.caracteristiques(h)
        ok = X.notna().all(axis=1)
        resultat.loc[ok, "API corrigée"] = h.loc[ok, "API_Temperature"] + \
            paquet["modele"].predict(paquet["normaliseur"].transform(X[ok][paquet["colonnes"]]))
    return resultat


st.title("Station météo : temps réel")


@st.fragment(run_every=30)
def direct():
    mesures = lire_mesures()
    if mesures is None:
        st.warning("Aucune mesure : vérifier que `collecte_edge.py` tourne et que l'ESP32 publie.")
        return
    derniere = mesures.iloc[-1]
    age_s = (datetime.now(timezone.utc) - derniere.name).total_seconds()
    en_ligne = age_s < 2 * PERIODE_ESP32_S + 60

    # Bandeau d'alerte pluie (mesure actuelle ou prevision)
    prevision = lire_previsions_pluie()
    if derniere.get("Pluie") == 1:
        st.error("🌧️ **Il pleut** sur la station (capteur de pluie).")
    elif prevision is not None and pd.notna(prevision["Proba_pluie_3h"]) and prevision["Proba_pluie_3h"] >= 0.5:
        st.warning(f"☔ **Pluie probable dans les 3 h** : {100 * prevision['Proba_pluie_3h']:.0f} % "
                   f"(pression {prevision['Tendance']}, Δp 3 h = {prevision['dP_3h']} hPa)")

    etat = "🟢 en ligne" if en_ligne else "🔴 hors ligne"
    st.caption(f"Station {etat} · dernière mesure il y a {age_s / 60:.0f} min "
               f"({derniere.name:%d/%m %H:%M} UTC, n° {int(derniere['seq'])})")
    precedente = mesures.iloc[-2] if len(mesures) > 1 else derniere

    def delta(col, unite):
        a, b = derniere.get(col), precedente.get(col)
        return f"{a - b:+.1f} {unite}" if pd.notna(a) and pd.notna(b) else None

    def valeur(col, unite, fmt="{:.1f}"):
        v = derniere.get(col)
        return (fmt.format(v) + " " + unite) if pd.notna(v) else "—"

    c = st.columns(6)
    c[0].metric("Température", valeur("Temperature", "°C"), delta("Temperature", "°C"))
    c[1].metric("Humidité", valeur("Humidite", "%"), delta("Humidite", "%"))
    c[2].metric("Pression", valeur("Pression", "hPa"), delta("Pression", "hPa"))
    c[3].metric("Luminosité", valeur("Luminosite", "%"), delta("Luminosite", "%"))
    c[4].metric("Pluie", "oui" if derniere.get("Pluie") == 1 else "non")
    c[5].metric("Batterie", valeur("Batterie", "V", "{:.2f}"),
                f"Wi-Fi {derniere['RSSI']:.0f} dBm" if pd.notna(derniere.get("RSSI")) else None,
                delta_color="off")


direct()

# --------------------------------------------------
# Historique
# --------------------------------------------------
st.subheader("Historique")
mesures = lire_mesures()
if mesures is not None:
    periodes = {"6 h": 6, "24 h": 24, "3 jours": 72, "7 jours": 168, "Tout": None}
    choix = st.radio("Période", list(periodes), index=1, horizontal=True)
    heures = periodes[choix]
    vue = mesures if heures is None else mesures[mesures.index >= mesures.index.max() - pd.Timedelta(hours=heures)]
    onglets = st.tabs(["Température", "Humidité", "Pression", "Luminosité", "Pluie"])
    for onglet, col in zip(onglets, ["Temperature", "Humidite", "Pression", "Luminosite", "Pluie"]):
        with onglet:
            st.line_chart(vue[[col]], height=280)

# --------------------------------------------------
# Comparaison mesures / API
# --------------------------------------------------
st.subheader("Mesures, API brute et API corrigée (température, moyennes horaires)")
comparaison = comparaison_api()
if comparaison is not None and len(comparaison) > 0:
    st.line_chart(comparaison, height=300)
    c = st.columns(len(comparaison.columns) - 1)
    for i, col in enumerate(comparaison.columns[1:]):
        ecart = (comparaison[col] - comparaison["mesure"]).abs().mean()
        c[i].metric(f"MAE {col}", f"{ecart:.2f} °C")
    st.caption("Ces heures ont aussi servi à entraîner la correction : l'erreur mesurée "
               "sur des heures de test est dans modeles/metriques_biais.json.")
else:
    st.info("Comparaison disponible quand `open_meteo.py` et la collecte tournent depuis quelques heures.")
