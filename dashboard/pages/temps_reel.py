# ==================================================
# B7 : PAGE « TEMPS REEL »
#  - mesures en direct (rafraichissement toutes les 30 s), etat de la station, batterie
#  - historique avec choix de la periode
#  - comparaison mesures / API brute / API corrigee
#  - bandeau d'alerte pluie
# Regle : une information trop vieille n'est jamais montree comme actuelle.
# ==================================================

import pickle
import sys
from datetime import datetime, timezone
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE / "serveur"))
sys.path.insert(0, str(RACINE / "donnees"))
sys.path.insert(0, str(RACINE / "ia-classification"))
import parametres as P  # noqa: E402
import nettoyage  # noqa: E402
from lecture import lire_csv  # noqa: E402

PERIODE_ESP32_S = 300
AGE_MAX_PREVISION_MIN = 30
GRANDEURS = {"Temperature": ("Température", "°C"), "Humidite": ("Humidité", "%"),
             "Pression": ("Pression", "hPa"), "Luminosite": ("Luminosité", "%")}
# Couleurs lisibles sur fond clair et sombre, et differentes pour un daltonien ; tirets en plus
SERIES = ["Mesure", "API brute", "API corrigée"]
COULEURS = ["#257de0", "#f47230", "#7a7a7a"]
TIRETS = [[1, 0], [6, 3], [2, 2]]


@st.cache_data(ttl=25)
def lire_mesures():
    df = lire_csv(P.CSV_MESURES)
    if df is None:
        return None
    for c in P.ENTETE_MESURES[1:]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df.set_index("Date_Heure").sort_index()


@st.cache_data(ttl=25)
def lire_prevision_pluie():
    """Derniere prevision, avec son age en minutes."""
    df = lire_csv(P.CSV_PREVISIONS_PLUIE)
    if df is None:
        return None
    return df.iloc[-1]


@st.cache_data(ttl=300)
def comparaison_api():
    """Moyennes horaires mesurees, API brute et API corrigee par le modele de biais."""
    brutes, api = lire_csv(P.CSV_MESURES), nettoyage.charger_api()
    if brutes is None or api is None:
        return None
    mesures, _ = nettoyage.nettoyer(brutes.sort_values("Date_Heure"))
    h = nettoyage.horaire(mesures).join(api, how="inner")
    h = h[["Temperature", "API_Temperature", "API_Humidite", "API_Vent",
           "API_Nuages", "API_Rayonnement"]].dropna(subset=["API_Temperature"])
    resultat = pd.DataFrame({"Mesure": h["Temperature"], "API brute": h["API_Temperature"]})
    if P.MODELE_BIAIS.exists():
        import entrainer_biais
        with open(P.MODELE_BIAIS, "rb") as f:
            paquet = pickle.load(f)
        X = entrainer_biais.caracteristiques(h)
        ok = X.notna().all(axis=1)
        if ok.any():
            resultat.loc[ok, "API corrigée"] = h.loc[ok, "API_Temperature"] + \
                paquet["modele"].predict(paquet["normaliseur"].transform(X[ok][paquet["colonnes"]]))
    return resultat


def duree(secondes):
    """Age lisible : 4 min, 3 h, 2 jours."""
    minutes = secondes / 60
    if minutes < 1:
        return "moins d'une minute"
    if minutes < 120:
        return f"{minutes:.0f} min"
    if minutes < 48 * 60:
        return f"{minutes / 60:.0f} h"
    return f"{minutes / 1440:.0f} jours"


def axe_temps():
    return alt.X("Date_Heure:T", title="heure UTC", scale=alt.Scale(type="utc"),
                 axis=alt.Axis(format="%d/%m %H:%M", labelAngle=0, tickCount=6))


def couper_aux_pannes(serie, trou="20min"):
    """Une ligne vide au milieu de chaque panne : la courbe s'interrompt au lieu de la traverser."""
    ecarts = serie.index.to_series().diff() > pd.Timedelta(trou)
    vides = pd.Series(float("nan"), index=serie.index[ecarts] - pd.Timedelta("1s"), name=serie.name)
    return pd.concat([serie, vides]).sort_index() if len(vides) else serie


st.title("Station météo : temps réel")
if P.MARQUE_DEMO.exists():
    st.info("**Démonstration : données simulées.** Aucune de ces valeurs ne vient de la vraie station.", icon="🧪")


@st.fragment(run_every=30)
def direct():
    mesures = lire_mesures()
    if mesures is None:
        st.warning("Aucune mesure : vérifier que `collecte_edge.py` tourne et que l'ESP32 publie.")
        return
    derniere = mesures.iloc[-1]
    maintenant = datetime.now(timezone.utc)
    age_s = (maintenant - derniere.name).total_seconds()
    horloge_fausse = age_s < -60
    en_ligne = not horloge_fausse and age_s < 2 * PERIODE_ESP32_S + 60

    # Bandeau : panne, pluie mesuree, puis pluie prevue
    prevision = lire_prevision_pluie()
    prevision_recente = prevision is not None and \
        abs((maintenant - prevision["Date_Heure"]).total_seconds()) < 60 * AGE_MAX_PREVISION_MIN
    if horloge_fausse:
        st.error(f"🕒 La dernière mesure est datée de **{duree(-age_s)} dans le futur** : "
                 "l'horloge de l'ESP32 ou du Raspberry Pi est fausse.")
    elif not en_ligne:
        st.error(f"🔴 **Station hors ligne depuis {duree(age_s)}.** Les valeurs ci-dessous sont les "
                 "dernières reçues, pas le temps actuel.")
    elif derniere["Pluie"] == 1:
        st.error("🌧️ **Il pleut** sur la station (capteur de pluie).")
    elif prevision_recente and prevision.get("Pluie_prevue") == 1:
        st.warning(f"☔ **Risque de pluie dans les 3 h** : {100 * prevision['Proba_pluie_3h']:.0f} % "
                   f"(pression en {prevision['Tendance']}, Δp 3 h = {prevision['dP_3h']} hPa)"
                   .replace("en stable", "stable"))

    numero = "" if pd.isna(derniere["seq"]) else f", n° {int(derniere['seq'])}"
    etat = "🟢 en ligne" if en_ligne else "🔴 hors ligne"
    st.caption(f"Station {etat} · dernière mesure " + ("" if horloge_fausse else f"il y a {duree(age_s)} ")
               + f"({derniere.name:%d/%m/%Y %H:%M} UTC{numero})")

    muets = [nom for c, (nom, _) in GRANDEURS.items() if pd.isna(derniere[c])]
    if pd.isna(derniere["Pluie"]):
        muets.append("Pluie")
    if muets:
        st.warning(f"⚠️ Pas de valeur valide : **{', '.join(muets)}**. Vérifier le capteur et son câblage.")
    precedente = mesures.iloc[-2] if len(mesures) > 1 else derniere

    def delta(col, unite):
        a, b = derniere[col], precedente[col]
        return f"{a - b:+.1f} {unite}" if pd.notna(a) and pd.notna(b) else None

    def valeur(col, unite, fmt="{:.1f}"):
        v = derniere[col]
        return (fmt.format(v) + " " + unite) if pd.notna(v) else "—"

    c = st.columns(3) + st.columns(3)
    for case, (col, (nom, unite)) in zip(c, GRANDEURS.items()):
        case.metric(nom, valeur(col, unite), delta(col, unite), delta_color="off",
                    help="En petit : écart avec la mesure précédente")
    c[4].metric("Pluie", {1: "oui", 0: "non"}.get(derniere["Pluie"], "—"))
    c[5].metric("Batterie", valeur("Batterie", "V", "{:.2f}"),
                help="Tension de la batterie, si elle est branchée sur J6")
    if pd.notna(derniere["RSSI"]):
        qualite = "bon" if derniere["RSSI"] > -67 else "correct" if derniere["RSSI"] > -75 else "faible"
        st.caption(f"Signal Wi-Fi : {derniere['RSSI']:.0f} dBm ({qualite})")
    if prevision_recente and pd.notna(prevision["Proba_pluie_3h"]):
        st.caption(f"Probabilité de pluie dans les 3 h : {100 * prevision['Proba_pluie_3h']:.0f} %")
    elif en_ligne:
        st.caption("Pas de prévision de pluie récente (il faut environ 6 h de mesures et le service `meteo-inference`).")


direct()

# --------------------------------------------------
# Historique
# --------------------------------------------------
st.subheader("Historique")
mesures = lire_mesures()
if mesures is None:
    st.info("L'historique apparaîtra avec la première mesure.")
else:
    periodes = {"6 h": 6, "24 h": 24, "3 jours": 72, "7 jours": 168, "Tout": None}
    choix = st.radio("Période", list(periodes), index=1, horizontal=True)
    heures = periodes[choix]
    vue = mesures if heures is None else mesures[mesures.index >= mesures.index.max() - pd.Timedelta(hours=heures)]
    # Au plus environ 1500 points par courbe : au-dela, la page devient lente sans rien montrer de plus
    pas = max(5, round((vue.index.max() - vue.index.min()).total_seconds() / 60 / 1500))
    onglets = st.tabs([nom for nom, _ in GRANDEURS.values()] + ["Pluie"])
    for onglet, (col, (nom, unite)) in zip(onglets, GRANDEURS.items()):
        with onglet:
            serie = vue[col].dropna()
            if serie.empty:
                st.info(f"Aucune valeur de {nom.lower()} sur cette période.")
                continue
            if pas > 5:
                serie = serie.resample(f"{pas}min").mean().dropna()
            donnees = couper_aux_pannes(serie, f"{max(20, 3 * pas)}min").rename_axis("Date_Heure").reset_index()
            st.altair_chart(alt.Chart(donnees).mark_line(color=COULEURS[0], strokeWidth=2).encode(
                x=axe_temps(), y=alt.Y(f"{col}:Q", title=f"{nom} ({unite})", scale=alt.Scale(zero=False)),
                tooltip=[alt.Tooltip("Date_Heure:T", title="UTC", format="%d/%m %H:%M"),
                         alt.Tooltip(f"{col}:Q", title=f"{nom} ({unite})", format=".1f")],
            ).properties(height=280))
    with onglets[-1]:
        pluie = vue["Pluie"].dropna()
        if pluie.empty:
            st.info("Aucune valeur de pluie sur cette période.")
        else:
            parts = (100 * pluie.resample("1h").mean()).dropna().rename("part").rename_axis("Date_Heure").reset_index()
            st.altair_chart(alt.Chart(parts).mark_bar(color=COULEURS[0]).encode(
                x=axe_temps(), y=alt.Y("part:Q", title="Mesures avec pluie (% de l'heure)",
                                       scale=alt.Scale(domain=[0, 100])),
                tooltip=[alt.Tooltip("Date_Heure:T", title="UTC", format="%d/%m %H:%M"),
                         alt.Tooltip("part:Q", title="% de l'heure", format=".0f")],
            ).properties(height=280))

# --------------------------------------------------
# Comparaison mesures / API
# --------------------------------------------------
st.subheader("Température : mesure, API brute et API corrigée")
comparaison = comparaison_api()
if comparaison is not None and len(comparaison) > 0:
    comparaison.index.name = "Date_Heure"
    presentes = [s for s in SERIES if s in comparaison]
    longues = comparaison.reset_index().melt("Date_Heure", var_name="Série", value_name="T")
    st.altair_chart(alt.Chart(longues).mark_line(strokeWidth=2).encode(
        x=axe_temps(), y=alt.Y("T:Q", title="Température (°C)", scale=alt.Scale(zero=False)),
        color=alt.Color("Série:N", scale=alt.Scale(domain=presentes, range=COULEURS[:len(presentes)]),
                        legend=alt.Legend(orient="top", title=None)),
        strokeDash=alt.StrokeDash("Série:N", scale=alt.Scale(domain=presentes, range=TIRETS[:len(presentes)]),
                                  legend=None),
        tooltip=[alt.Tooltip("Date_Heure:T", title="UTC", format="%d/%m %H:%M"), "Série:N",
                 alt.Tooltip("T:Q", title="°C", format=".1f")],
    ).properties(height=300))
    c = st.columns(max(2, len(presentes) - 1))
    for case, col in zip(c, presentes[1:]):
        ecart = (comparaison[col] - comparaison["Mesure"]).abs().mean()
        case.metric(f"Erreur moyenne, {col}", "—" if pd.isna(ecart) else f"{ecart:.2f} °C")
    if "API corrigée" in presentes:
        st.caption("Ces heures ont aussi servi à entraîner la correction : cette erreur est donc trop optimiste. "
                   "L'erreur sur des heures de test est dans `modeles/metriques_biais.json`.")
else:
    st.info("Comparaison disponible quand `open_meteo.py` et la collecte tournent depuis quelques heures.")
