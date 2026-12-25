import os
import re
import json
import urllib.parse
from datetime import datetime, timedelta, timezone
import requests
import feedparser
import pandas as pd
import altair as alt
import streamlit as st

st.set_page_config(
    page_title="ICMR-NIE | Tamil Nadu HRI Event-Based Surveillance",
    page_icon="🌡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

IST = timezone(timedelta(hours=5, minutes=30))

# Canonical 38 Districts of Tamil Nadu with Agro-Climatic Zones & Zone-Specific Heat Index Thresholds (°C)
# Zones: Coastal, North Eastern, North Western, Western, Cauvery Delta, Southern, High Altitude
ZONE_THRESHOLDS = {
    "Coastal": {"watch": 38.0, "alert": 40.5, "critical": 43.5},          # High humidity amplifies thermal stress earlier
    "North Eastern": {"watch": 40.0, "alert": 42.5, "critical": 45.0},    # Hot interior plains (Vellore, Ranipet, TVM)
    "North Western": {"watch": 39.5, "alert": 42.0, "critical": 44.5},
    "Western": {"watch": 39.0, "alert": 41.5, "critical": 44.0},
    "Cauvery Delta": {"watch": 39.0, "alert": 41.5, "critical": 44.0},
    "Southern": {"watch": 39.5, "alert": 42.0, "critical": 44.5},
    "High Altitude": {"watch": 30.0, "alert": 32.5, "critical": 35.0},    # Nilgiris hill zone acclimatization threshold
}

TN_38_DISTRICTS_META = {
    "Ariyalur": {"lat": 11.1401, "lon": 79.0786, "zone": "Cauvery Delta", "aliases": ["ariyalur"]},
    "Chengalpattu": {"lat": 12.6921, "lon": 79.9757, "zone": "Coastal", "aliases": ["chengalpattu", "chengalpet"]},
    "Chennai": {"lat": 13.0827, "lon": 80.2707, "zone": "Coastal", "aliases": ["chennai", "madras"]},
    "Coimbatore": {"lat": 11.0168, "lon": 76.9558, "zone": "Western", "aliases": ["coimbatore", "kovai"]},
    "Cuddalore": {"lat": 11.7480, "lon": 79.7714, "zone": "Coastal", "aliases": ["cuddalore"]},
    "Dharmapuri": {"lat": 12.1211, "lon": 78.1582, "zone": "North Western", "aliases": ["dharmapuri"]},
    "Dindigul": {"lat": 10.3673, "lon": 77.9803, "zone": "Southern", "aliases": ["dindigul"]},
    "Erode": {"lat": 11.3410, "lon": 77.7172, "zone": "Western", "aliases": ["erode"]},
    "Kallakurichi": {"lat": 11.7384, "lon": 78.9639, "zone": "North Eastern", "aliases": ["kallakurichi"]},
    "Kancheepuram": {"lat": 12.8342, "lon": 79.7036, "zone": "North Eastern", "aliases": ["kancheepuram", "kanchipuram"]},
    "Kanniyakumari": {"lat": 8.0883, "lon": 77.5385, "zone": "Coastal", "aliases": ["kanniyakumari", "kanyakumari", "nagercoil"]},
    "Karur": {"lat": 10.9601, "lon": 78.0766, "zone": "Western", "aliases": ["karur"]},
    "Krishnagiri": {"lat": 12.5186, "lon": 78.2137, "zone": "North Western", "aliases": ["krishnagiri", "hosur"]},
    "Madurai": {"lat": 9.9252, "lon": 78.1198, "zone": "Southern", "aliases": ["madurai"]},
    "Mayiladuthurai": {"lat": 11.1018, "lon": 79.6526, "zone": "Cauvery Delta", "aliases": ["mayiladuthurai"]},
    "Nagapattinam": {"lat": 10.7672, "lon": 79.8449, "zone": "Cauvery Delta", "aliases": ["nagapattinam"]},
    "Namakkal": {"lat": 11.2189, "lon": 78.1674, "zone": "North Western", "aliases": ["namakkal"]},
    "Nilgiris": {"lat": 11.4916, "lon": 76.7337, "zone": "High Altitude", "aliases": ["nilgiris", "ooty", "udhagamandalam"]},
    "Perambalur": {"lat": 11.2342, "lon": 78.8807, "zone": "North Eastern", "aliases": ["perambalur"]},
    "Pudukkottai": {"lat": 10.3797, "lon": 78.8208, "zone": "Southern", "aliases": ["pudukkottai", "pudukottai"]},
    "Ramanathapuram": {"lat": 9.3639, "lon": 78.8395, "zone": "Southern", "aliases": ["ramanathapuram", "ramnad"]},
    "Ranipet": {"lat": 12.9277, "lon": 79.3193, "zone": "North Eastern", "aliases": ["ranipet"]},
    "Salem": {"lat": 11.6643, "lon": 78.1460, "zone": "North Western", "aliases": ["salem"]},
    "Sivaganga": {"lat": 9.8433, "lon": 78.4809, "zone": "Southern", "aliases": ["sivaganga", "sivagangai"]},
    "Tenkasi": {"lat": 8.9590, "lon": 77.3152, "zone": "Southern", "aliases": ["tenkasi"]},
    "Thanjavur": {"lat": 10.7870, "lon": 79.1378, "zone": "Cauvery Delta", "aliases": ["thanjavur", "tanjore"]},
    "Theni": {"lat": 10.0104, "lon": 77.4768, "zone": "Southern", "aliases": ["theni"]},
    "Thoothukudi": {"lat": 8.7642, "lon": 78.1348, "zone": "Coastal", "aliases": ["thoothukudi", "tuticorin"]},
    "Tiruchirappalli": {"lat": 10.7905, "lon": 78.7047, "zone": "Cauvery Delta", "aliases": ["tiruchirappalli", "trichy", "tiruchy"]},
    "Tirunelveli": {"lat": 8.7139, "lon": 77.7567, "zone": "Southern", "aliases": ["tirunelveli", "nellai"]},
    "Tirupathur": {"lat": 12.4950, "lon": 78.5678, "zone": "North Eastern", "aliases": ["tirupathur", "tirupattur"]},
    "Tiruppur": {"lat": 11.1085, "lon": 77.3411, "zone": "Western", "aliases": ["tiruppur", "tirupur"]},
    "Tiruvallur": {"lat": 13.1438, "lon": 79.9089, "zone": "Coastal", "aliases": ["tiruvallur", "thiruvallur"]},
    "Tiruvannamalai": {"lat": 12.2253, "lon": 79.0747, "zone": "North Eastern", "aliases": ["tiruvannamalai", "thiruvannamalai"]},
    "Tiruvarur": {"lat": 10.7661, "lon": 79.6344, "zone": "Cauvery Delta", "aliases": ["tiruvarur", "thiruvarur"]},
    "Vellore": {"lat": 12.9165, "lon": 79.1325, "zone": "North Eastern", "aliases": ["vellore"]},
    "Viluppuram": {"lat": 11.9401, "lon": 79.4861, "zone": "Coastal", "aliases": ["viluppuram", "villupuram"]},
    "Virudhunagar": {"lat": 9.5680, "lon": 77.9624, "zone": "Southern", "aliases": ["virudhunagar"]},
}

# Bilingual HRI & Extreme Heat Keywords
HRI_KEYWORDS_EN = [
    "heatstroke", "heat stroke", "sunstroke", "heat exhaustion",
    "heat wave", "heatwave", "dehydration", "hyperthermia",
    "heat-related death", "scorching heat", "heat illness", "heat cramps"
]
HRI_KEYWORDS_TA = [
    "வெயில்", "வெப்ப அலை", "வெப்பத் தாக்கம்", "சூரியக் கதிர் தாக்கம்",
    "நீர்ச்சத்து குறைபாடு", "வெயில் கொடுமை", "வெப்பம்"
]

NOISE_EXCLUSIONS = [
    "csk", "chennai super kings", "ipl", "cricket", "box office",
    "movie", "cinema", "election heat", "political heat", "recipe"
]

MORTALITY_TERMS = ["death", "died", "dead", "fatality", "fatalities", "succumbed", "மரணம்", "உயிரிழப்பு", "பலி"]
MORBIDITY_TERMS = ["hospital", "admitted", "fainted", "collapse", "collapsed", "exhaustion", "heatstroke", "sunstroke", "dehydration", "மருத்துவமனை", "மயக்கம்"]
VULNERABLE_TERMS = ["school", "student", "children", "elderly", "worker", "labour", "outdoor", "farmer", "pregnant", "பள்ளி", "மாணவர்", "தொழிலாளர்"]


def compute_heat_index_c(temp_c: float, rh: float) -> float:
    """Compute Heat Index in Celsius using Rothfusz regression when T >= 27C and RH >= 40%."""
    if temp_c < 27.0 or rh < 40.0:
        return round(temp_c, 1)
    t_f = (temp_c * 9.0 / 5.0) + 32.0
    hi_f = (
        -42.379
        + 2.04901523 * t_f
        + 10.14333127 * rh
        - 0.22475541 * t_f * rh
        - 0.00683783 * (t_f ** 2)
        - 0.05481717 * (rh ** 2)
        + 0.00122874 * (t_f ** 2) * rh
        + 0.00085282 * t_f * (rh ** 2)
        - 0.00000199 * (t_f ** 2) * (rh ** 2)
    )
    return round((hi_f - 32.0) * 5.0 / 9.0, 1)


def normalize_district(text: str) -> str:
    """Match text against canonical 38 Tamil Nadu districts."""
    low = text.lower()
    for district, info in TN_38_DISTRICTS_META.items():
        for alias in info["aliases"]:
            if re.search(rf"\b{re.escape(alias)}\b", low):
                return district
    return "Tamil Nadu (Statewide)"


def classify_hri_signal(title: str, summary: str) -> dict:
    """Classify news text into HRI severity tier, clinical category, and setting."""
    combined = f"{title} {summary}".lower()
    if any(noise in combined for noise in NOISE_EXCLUSIONS):
        return {"is_relevant": False}

    matched_en = [kw for kw in HRI_KEYWORDS_EN if kw in combined]
    matched_ta = [kw for kw in HRI_KEYWORDS_TA if kw in combined]
    if not matched_en and not matched_ta:
        return {"is_relevant": False}

    is_mortality = any(t in combined for t in MORTALITY_TERMS)
    is_morbidity = any(t in combined for t in MORBIDITY_TERMS)
    is_vulnerable = any(t in combined for t in VULNERABLE_TERMS)

    if is_mortality:
        tier = "Mortality"
        clinical = "Suspected HRI Death"
        score = 0.95
    elif is_morbidity:
        tier = "Morbidity"
        clinical = "Suspected Heatstroke / Heat Exhaustion"
        score = 0.85
    elif is_vulnerable:
        tier = "Vulnerable Group"
        clinical = "Vulnerable Exposure Alert"
        score = 0.75
    else:
        tier = "Thermal Watch"
        clinical = "Extreme Heat Advisory"
        score = 0.65

    setting = "General / Community"
    if any(w in combined for w in ["school", "student", "பள்ளி", "மாணவர்"]):
        setting = "School / Educational"
    elif any(w in combined for w in ["worker", "labour", "construction", "farmer", "தொழிலாளர்"]):
        setting = "Outdoor Labor / Agriculture"
    elif any(w in combined for w in ["bus", "station", "transit", "road", "highway"]):
        setting = "Public Transit / Outdoor"

    return {
        "is_relevant": True,
        "Signal_Tier": tier,
        "Clinical_Presentation": clinical,
        "Setting": setting,
        "AI_Confidence": score,
        "Matched_Keywords": ", ".join(matched_en + matched_ta),
    }


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_imd_district_bulletins() -> dict:
    """Fetch official IMD / RMC Chennai heatwave warning headlines via RSS/API fallback."""
    imd_warnings = {d: "No Active IMD Warning" for d in TN_38_DISTRICTS_META}
    query = urllib.parse.quote('("IMD" OR "RMC Chennai" OR "Meteorological") ("Tamil Nadu") ("heat wave" OR "heatwave" OR "yellow alert" OR "orange alert" OR "red alert")')
    rss_url = f"https://news.google.com/rss/search?q={query}&hl=en-IN&gl=IN&ceid=IN:en"
    try:
        feed = feedparser.parse(rss_url)
        for entry in feed.entries[:25]:
            title = entry.get("title", "")
            low = title.lower()
            if "red alert" in low:
                level = "IMD Red Alert (Heatwave)"
            elif "orange alert" in low:
                level = "IMD Orange Alert (Heatwave)"
            elif "yellow alert" in low or "heat wave" in low or "heatwave" in low:
                level = "IMD Yellow Watch (Heat)"
            else:
                continue

            matched_any = False
            for d, info in TN_38_DISTRICTS_META.items():
                if any(re.search(rf"\b{re.escape(a)}\b", low) for a in info["aliases"]):
                    imd_warnings[d] = level
                    matched_any = True
            if not matched_any and "tamil nadu" in low:
                for d in imd_warnings:
                    if imd_warnings[d] == "No Active IMD Warning":
                        imd_warnings[d] = f"Statewide {level}"
    except Exception:
        pass
    return imd_warnings


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_tn_live_weather() -> pd.DataFrame:
    """Fetch live temperature & humidity for all 38 districts using Open-Meteo batch API + IMD bulletins."""
    districts = list(TN_38_DISTRICTS_META.keys())
    lats = ",".join(str(TN_38_DISTRICTS_META[d]["lat"]) for d in districts)
    lons = ",".join(str(TN_38_DISTRICTS_META[d]["lon"]) for d in districts)
    url = (
        f"https://api.open-meteo.com/v1/forecast?latitude={lats}&longitude={lons}"
        "&current=temperature_2m,relative_humidity_2m,apparent_temperature"
        "&daily=temperature_2m_max&timezone=Asia%2FKolkata&forecast_days=1"
    )
    imd_map = fetch_imd_district_bulletins()
    rows = []
    try:
        resp = requests.get(url, timeout=15)
        resp.raise_for_status()
        payload = resp.json()
        if isinstance(payload, dict):
            payload = [payload]
        for idx, d in enumerate(districts):
            item = payload[idx] if idx < len(payload) else {}
            curr = item.get("current", {})
            daily = item.get("daily", {})
            temp_c = float(curr.get("temperature_2m", 34.0))
            rh = float(curr.get("relative_humidity_2m", 55.0))
            max_temp = float(daily.get("temperature_2m_max", [temp_c])[0])
            hi_c = compute_heat_index_c(max_temp, rh)
            zone = TN_38_DISTRICTS_META[d]["zone"]
            rows.append({
                "District": d,
                "Agro_Zone": zone,
                "lat": TN_38_DISTRICTS_META[d]["lat"],
                "lon": TN_38_DISTRICTS_META[d]["lon"],
                "Current_Temp_C": round(temp_c, 1),
                "Max_Temp_C": round(max_temp, 1),
                "Humidity_Pct": round(rh, 0),
                "Heat_Index_C": hi_c,
                "Zone_Critical_Threshold_C": ZONE_THRESHOLDS[zone]["critical"],
                "IMD_Bulletin": imd_map.get(d, "No Active IMD Warning"),
            })
    except Exception:
        for d in districts:
            zone = TN_38_DISTRICTS_META[d]["zone"]
            rows.append({
                "District": d,
                "Agro_Zone": zone,
                "lat": TN_38_DISTRICTS_META[d]["lat"],
                "lon": TN_38_DISTRICTS_META[d]["lon"],
                "Current_Temp_C": 35.0,
                "Max_Temp_C": 37.5,
                "Humidity_Pct": 55.0,
                "Heat_Index_C": 40.2,
                "Zone_Critical_Threshold_C": ZONE_THRESHOLDS[zone]["critical"],
                "IMD_Bulletin": imd_map.get(d, "No Active IMD Warning"),
            })
    return pd.DataFrame(rows)


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_monthly_surveillance_pool(year: int, month: int) -> pd.DataFrame:
    """Fetch bilingual Google News RSS feeds for Tamil Nadu HRI signals within a given month."""
    start_dt = datetime(year, month, 1)
    end_dt = datetime(year + 1, 1, 1) if month == 12 else datetime(year, month + 1, 1)

    after_str = start_dt.strftime("%Y-%m-%d")
    before_str = end_dt.strftime("%Y-%m-%d")

    queries = [
        f"Tamil Nadu heatstroke OR sunstroke OR heatwave after:{after_str} before:{before_str}",
        f"Tamil Nadu heat exhaustion OR dehydration OR scorching heat after:{after_str} before:{before_str}",
        f"தமிழ்நாடு வெயில் OR வெப்ப அலை OR வெப்பத் தாக்கம் after:{after_str} before:{before_str}",
    ]

    records = []
    seen_links = set()

    for q in queries:
        encoded_q = urllib.parse.quote(q)
        rss_url = f"https://news.google.com/rss/search?q={encoded_q}&hl=en-IN&gl=IN&ceid=IN:en"
        try:
            feed = feedparser.parse(rss_url)
            for entry in feed.entries[:40]:
                link = entry.get("link", "")
                if not link or link in seen_links:
                    continue
                seen_links.add(link)

                title = entry.get("title", "")
                summary = re.sub(r"<[^>]+>", " ", entry.get("summary", ""))
                pub_parsed = entry.get("published_parsed")
                if pub_parsed:
                    ev_dt = datetime(*pub_parsed[:6], tzinfo=timezone.utc).astimezone(IST)
                else:
                    ev_dt = datetime.now(IST)

                if not (start_dt.date() <= ev_dt.date() < end_dt.date()):
                    continue

                cls = classify_hri_signal(title, summary)
                if not cls.get("is_relevant"):
                    continue

                district = normalize_district(f"{title} {summary}")
                records.append({
                    "Event_Date": ev_dt.strftime("%Y-%m-%d"),
                    "District (38)": district,
                    "Headline": title,
                    "Signal_Tier": cls["Signal_Tier"],
                    "Clinical_Presentation": cls["Clinical_Presentation"],
                    "Setting": cls["Setting"],
                    "AI_Confidence": cls["AI_Confidence"],
                    "Matched_Keywords": cls["Matched_Keywords"],
                    "Verification_Status": "Pending Verification",
                    "Source_URL": link,
                })
        except Exception:
            continue

    if not records:
        return pd.DataFrame(columns=[
            "Event_Date", "District (38)", "Headline", "Signal_Tier",
            "Clinical_Presentation", "Setting", "AI_Confidence",
            "Matched_Keywords", "Verification_Status", "Source_URL"
        ])

    return pd.DataFrame(records).sort_values("Event_Date", ascending=False).reset_index(drop=True)


@st.cache_data(show_spinner=False)
def load_tn_geojson(path="data/tamilnadu_38_districts.geojson"):
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return None


def evaluate_district_risk(weather_df: pd.DataFrame, signals_df: pd.DataFrame) -> pd.DataFrame:
    """Fuse agro-climatic zone Heat Index thresholds + IMD Bulletins + OSINT HRI signals into 4-Tier Risk."""
    base = weather_df.copy()
    if signals_df.empty:
        dist_agg = pd.DataFrame(columns=[
            "District", "Total_Signals", "Mortality_Signals", "Morbidity_Signals", "Vulnerable_Alerts"
        ])
    else:
        valid_sig = signals_df[signals_df["District (38)"].isin(TN_38_DISTRICTS_META.keys())]
        dist_agg = (
            valid_sig.groupby("District (38)")
            .agg(
                Total_Signals=("Headline", "count"),
                Mortality_Signals=("Signal_Tier", lambda s: (s == "Mortality").sum()),
                Morbidity_Signals=("Signal_Tier", lambda s: (s == "Morbidity").sum()),
                Vulnerable_Alerts=("Signal_Tier", lambda s: (s == "Vulnerable Group").sum()),
            )
            .reset_index()
            .rename(columns={"District (38)": "District"})
        )

    merged = base.merge(dist_agg, on="District", how="left").fillna({
        "Total_Signals": 0,
        "Mortality_Signals": 0,
        "Morbidity_Signals": 0,
        "Vulnerable_Alerts": 0,
    })

    for col in ["Total_Signals", "Mortality_Signals", "Morbidity_Signals", "Vulnerable_Alerts"]:
        merged[col] = merged[col].astype(int)

    def assign_risk(row):
        hi = row["Heat_Index_C"]
        zone = row["Agro_Zone"]
        thresh = ZONE_THRESHOLDS[zone]
        mort = row["Mortality_Signals"]
        morb = row["Morbidity_Signals"]
        tot = row["Total_Signals"]
        imd = row["IMD_Bulletin"]

        if mort >= 1 or morb >= 3 or "IMD Red Alert" in imd or (hi >= thresh["critical"] and tot >= 1):
            return "Level 3: Critical"
        if hi >= thresh["critical"] or "IMD Orange Alert" in imd or (1 <= morb <= 2) or (hi >= thresh["alert"] and tot >= 1):
            return "Level 2: Alert"
        if hi >= thresh["watch"] or "IMD Yellow Watch" in imd or tot >= 1:
            return "Level 1: Watch"
        return "Level 0: Normal"

    merged["Risk_Level"] = merged.apply(assign_risk, axis=1)
    return merged


# --- UI HEADER & BRANDING ---
if os.path.exists("assets/icmr_nie_banner.png"):
    st.image("assets/icmr_nie_banner.png", use_container_width=True)

now_ist = datetime.now(IST)
title_col, status_col = st.columns([3, 1])
with title_col:
    st.title("🌡️ Tamil Nadu Heat-Related Illness (HRI) Early-Warning & EBS")
    st.caption("ICMR – National Institute of Epidemiology (NIE) | NPCCHH 38-District Agro-Climatic & OSINT Surveillance")
with status_col:
    st.metric("Surveillance Status", "38 Districts Active", delta=now_ist.strftime("%d %b %Y • %H:%M IST"))

# --- SIDEBAR CONTROLS ---
with st.sidebar:
    st.header("⚙️ Surveillance Controls")
    selected_year = st.selectbox("Year", [now_ist.year, now_ist.year - 1], index=0)
    selected_month = st.selectbox(
        "Month",
        list(range(1, 13)),
        index=now_ist.month - 1,
        format_func=lambda m: datetime(2000, m, 1).strftime("%B"),
    )
    selected_zones = st.multiselect(
        "Agro-Climatic Zone",
        list(ZONE_THRESHOLDS.keys()),
        default=list(ZONE_THRESHOLDS.keys()),
    )
    risk_filter = st.multiselect(
        "Filter Risk Tier",
        ["Level 3: Critical", "Level 2: Alert", "Level 1: Watch", "Level 0: Normal"],
        default=["Level 3: Critical", "Level 2: Alert", "Level 1: Watch", "Level 0: Normal"],
    )
    if st.button("🔄 Refresh Live Weather, IMD & OSINT"):
        st.cache_data.clear()
        st.rerun()

# --- FETCH LIVE DATA ---
with st.spinner("Fetching Open-Meteo Heat Index, IMD bulletins & bilingual OSINT HRI signals..."):
    weather_df = fetch_tn_live_weather()
    signals_df = fetch_monthly_surveillance_pool(selected_year, selected_month)
    district_risk_df = evaluate_district_risk(weather_df, signals_df)

# --- EPIWATCH EARLY-WARNING TRIAGE BANNER ---
critical_df = district_risk_df[district_risk_df["Risk_Level"] == "Level 3: Critical"]
alert_df = district_risk_df[district_risk_df["Risk_Level"] == "Level 2: Alert"]

if not critical_df.empty:
    crit_names = ", ".join(critical_df["District"].tolist())
    st.error(f"🚨 **CRITICAL HRI EARLY-WARNING ALERT ({len(critical_df)} Districts):** {crit_names} — Immediate NPCCHH & State Surveillance verification required.")
elif not alert_df.empty:
    alert_names = ", ".join(alert_df["District"].tolist())
    st.warning(f"⚠️ **HIGH HEAT WATCH / ALERT ({len(alert_df)} Districts):** {alert_names} — Zone-specific Heat Index threshold or HRI media signal triggered.")
else:
    st.success("✅ **No Critical HRI Clusters Detected** across Tamil Nadu's 38 districts for the current window.")

# --- TOP KPI METRICS ---
k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Peak TN Heat Index", f"{district_risk_df['Heat_Index_C'].max():.1f} °C", district_risk_df.loc[district_risk_df['Heat_Index_C'].idxmax(), 'District'])
k2.metric("Critical Districts", len(critical_df))
k3.metric("Alert Districts", len(alert_df))
k4.metric("Total HRI Signals", len(signals_df))
k5.metric("Suspected Fatalities", int((signals_df["Signal_Tier"] == "Mortality").sum()) if not signals_df.empty else 0)

# --- TABS ---
tab_map, tab_triage, tab_monthly, tab_zones = st.tabs([
    "🗺️ 38-District GIS & Heat Risk Map",
    "📋 Epidemiologist Verification Queue",
    "📊 Seasonal & Multi-Month Comparison",
    "🌾 Agro-Climatic Zone Thresholds",
])

with tab_map:
    map_col, table_col = st.columns([1.3, 1])
    filtered_risk = district_risk_df[
        (district_risk_df["Risk_Level"].isin(risk_filter)) &
        (district_risk_df["Agro_Zone"].isin(selected_zones))
    ]

    with map_col:
        st.subheader("38-District HRI Risk & Heat Index Spatial View")
        tn_geojson = load_tn_geojson()
        if tn_geojson:
            geo_features = alt.Data(values=tn_geojson["features"])
            choropleth = (
                alt.Chart(geo_features)
                .mark_geoshape(stroke="#374151", strokeWidth=0.8)
                .encode(
                    color=alt.Color(
                        "Heat_Index_C:Q",
                        scale=alt.Scale(scheme="orangered", domain=[28, 48]),
                        legend=alt.Legend(title="Heat Index (°C)", orient="bottom-left"),
                    ),
                    tooltip=[
                        alt.Tooltip("properties.district:N", title="District (38)"),
                        alt.Tooltip("Agro_Zone:N", title="Agro-Climatic Zone"),
                        alt.Tooltip("Risk_Level:N", title="Risk Tier"),
                        alt.Tooltip("Heat_Index_C:Q", title="Heat Index (°C)"),
                        alt.Tooltip("IMD_Bulletin:N", title="IMD Warning"),
                        alt.Tooltip("Total_Signals:Q", title="HRI Signals"),
                    ],
                )
                .transform_lookup(
                    lookup="properties.district",
                    from_=alt.LookupData(
                        district_risk_df,
                        key="District",
                        fields=["Agro_Zone", "Risk_Level", "Heat_Index_C", "IMD_Bulletin", "Total_Signals"],
                    ),
                )
                .project(type="mercator")
                .properties(height=500)
            )
            st.altair_chart(choropleth, use_container_width=True)
        else:
            st.info("ℹ️ Using built-in 38-district coordinate map. Upload `data/tamilnadu_38_districts.geojson` to enable polygon shading.")
            scatter_map = (
                alt.Chart(filtered_risk)
                .mark_circle(stroke="#1f2937", strokeWidth=1)
                .encode(
                    longitude="lon:Q",
                    latitude="lat:Q",
                    size=alt.Size("Heat_Index_C:Q", scale=alt.Scale(domain=[28, 48], range=[80, 450]), title="Heat Index (°C)"),
                    color=alt.Color(
                        "Risk_Level:N",
                        scale=alt.Scale(
                            domain=["Level 3: Critical", "Level 2: Alert", "Level 1: Watch", "Level 0: Normal"],
                            range=["#dc2626", "#f97316", "#eab308", "#22c55e"],
                        ),
                        title="Risk Tier",
                    ),
                    tooltip=["District", "Agro_Zone", "Risk_Level", "Heat_Index_C", "IMD_Bulletin", "Total_Signals"],
                )
                .project(type="mercator")
                .properties(height=500)
            )
            st.altair_chart(scatter_map, use_container_width=True)

    with table_col:
        st.subheader("District Risk Leaderboard (All 38)")
        display_cols = ["District", "Agro_Zone", "Risk_Level", "Heat_Index_C", "IMD_Bulletin", "Total_Signals"]
        st.dataframe(
            filtered_risk[display_cols].sort_values(["Risk_Level", "Heat_Index_C"], ascending=[False, False]),
            use_container_width=True,
            height=500,
            hide_index=True,
        )

with tab_triage:
    st.subheader("NPCCHH HRI Line-List & Epidemiologist Verification")
    if signals_df.empty:
        st.info("No HRI media signals captured for the selected month.")
    else:
        edited_df = st.data_editor(
            signals_df,
            column_config={
                "Verification_Status": st.column_config.SelectboxColumn(
                    "Verification Status",
                    options=["Pending Verification", "Verified HRI", "Ruled Out / Duplicate"],
                    required=True,
                ),
                "Source_URL": st.column_config.LinkColumn("Source Link"),
            },
            use_container_width=True,
            hide_index=True,
        )
        csv_data = edited_df.to_csv(index=False).encode("utf-8")
        st.download_button(
            "⬇️ Export Verified HRI Line-List (CSV)",
            data=csv_data,
            file_name=f"ICMR_NIE_TN_HRI_LineList_{selected_year}_{selected_month:02d}.csv",
            mime="text/csv",
        )

with tab_monthly:
    st.subheader("Multi-Month Seasonal Comparison (Selected Month vs. Prior Month)")
    prev_month = 12 if selected_month == 1 else selected_month - 1
    prev_year = selected_year - 1 if selected_month == 1 else selected_year
    prev_signals_df = fetch_monthly_surveillance_pool(prev_year, prev_month)

    curr_label = datetime(selected_year, selected_month, 1).strftime("%b %Y")
    prev_label = datetime(prev_year, prev_month, 1).strftime("%b %Y")

    comp_rows = []
    for label, df_m in [(prev_label, prev_signals_df), (curr_label, signals_df)]:
        for tier in ["Mortality", "Morbidity", "Vulnerable Group", "Thermal Watch"]:
            cnt = int((df_m["Signal_Tier"] == tier).sum()) if not df_m.empty else 0
            comp_rows.append({"Period": label, "Signal_Tier": tier, "Count": cnt})

    comp_df = pd.DataFrame(comp_rows)
    comp_chart = (
        alt.Chart(comp_df)
        .mark_bar()
        .encode(
            x=alt.X("Signal_Tier:N", title="HRI Signal Tier"),
            y=alt.Y("Count:Q", title="Signal Count"),
            color=alt.Color("Period:N", title="Month"),
            xOffset="Period:N",
            tooltip=["Period", "Signal_Tier", "Count"],
        )
        .properties(height=360)
    )
    st.altair_chart(comp_chart, use_container_width=True)

with tab_zones:
    st.subheader("Tamil Nadu 7 Agro-Climatic Zones — Custom Heat Index Thresholds")
    zone_rows = []
    for z, vals in ZONE_THRESHOLDS.items():
        dists = [d for d, m in TN_38_DISTRICTS_META.items() if m["zone"] == z]
        zone_rows.append({
            "Agro-Climatic Zone": z,
            "Watch Threshold (°C)": vals["watch"],
            "Alert Threshold (°C)": vals["alert"],
            "Critical Threshold (°C)": vals["critical"],
            "Districts Covered": ", ".join(dists),
        })
    st.dataframe(pd.DataFrame(zone_rows), use_container_width=True, hide_index=True)
