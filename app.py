import calendar
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode, urlunparse
from zoneinfo import ZoneInfo

import altair as alt
import feedparser
import pandas as pd
import requests
import streamlit as st

# =============================================================================
# 1. PAGE CONFIG & LIVE IST ROLLING 1-YEAR WINDOW
# =============================================================================
st.set_page_config(
    page_title="ICMR-NIE | Tamil Nadu Heat-Related Illness Surveillance (Triple-RSS)",
    layout="wide",
)

IST = ZoneInfo("Asia/Kolkata")


def get_live_ist_today():
    """Always evaluates live IST date so tomorrow automatically unlocks."""
    return datetime.now(IST).date()


today_ist = get_live_ist_today()
one_year_ago = today_ist - timedelta(days=365)

if "selected_date" not in st.session_state:
    st.session_state.selected_date = today_ist
if st.session_state.selected_date < one_year_ago:
    st.session_state.selected_date = one_year_ago
if st.session_state.selected_date > today_ist:
    st.session_state.selected_date = today_ist

if "monthly_kpi_filter" not in st.session_state:
    st.session_state.monthly_kpi_filter = "ALL"

# =============================================================================
# 2. LIVE WEATHER & HEAT INDEX RISK MONITOR (MAJOR TN CITIES)
# =============================================================================
TN_MAJOR_CITIES = [
    {"name": "Chennai", "lat": 13.0827, "lon": 80.2707, "coastal": True},
    {"name": "Coimbatore", "lat": 11.0168, "lon": 76.9558, "coastal": False},
    {"name": "Madurai", "lat": 9.9252, "lon": 78.1198, "coastal": False},
    {"name": "Trichy", "lat": 10.7905, "lon": 78.7047, "coastal": False},
    {"name": "Salem", "lat": 11.6643, "lon": 78.1460, "coastal": False},
    {"name": "Vellore", "lat": 12.9165, "lon": 79.1325, "coastal": False},
]


def compute_heat_index_c(temp_c: float, rh: float) -> float:
    """Computes NOAA Heat Index in Celsius from ambient temp (C) and RH (%)."""
    if temp_c is None or rh is None:
        return None
    if temp_c < 27.0:
        return temp_c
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
    return (hi_f - 32.0) * 5.0 / 9.0


def classify_heat_risk(temp_c: float, hi_c: float, rh: float, coastal: bool):
    """Returns IMD/NCDC-aligned risk badge & threshold note."""
    if temp_c is None:
        return "⚪ N/A", "Data unavailable"
    if temp_c >= 40.0 or (coastal and temp_c >= 37.0) or (hi_c is not None and hi_c >= 51.0):
        return "🔴 Danger / Heatwave", "High HRI risk"
    if (hi_c is not None and hi_c >= 41.0) or temp_c >= 36.0:
        return "🟠 Extreme Caution", "Evaporation impaired if RH>75%" if (rh and rh > 75) else "Elevated heat stress"
    if (hi_c is not None and hi_c >= 32.0) or temp_c >= 32.0:
        return "🟡 Caution", "Moderate heat load"
    return "🟢 Normal", "Within comfort range"


@st.cache_data(ttl=900, show_spinner=False)
def fetch_tn_live_weather():
    """Fetches current temp, feels-like, humidity, and wind for major TN cities."""
    lats = ",".join(str(c["lat"]) for c in TN_MAJOR_CITIES)
    lons = ",".join(str(c["lon"]) for c in TN_MAJOR_CITIES)
    host = ".".join(["api", "open-meteo", "com"])
    params = urlencode(
        {
            "latitude": lats,
            "longitude": lons,
            "current": "temperature_2m,relative_humidity_2m,apparent_temperature,wind_speed_10m",
            "timezone": "Asia/Kolkata",
        }
    )
    url = urlunparse(("https", host, "/v1/forecast", "", params, ""))
    try:
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        payload = resp.json()
        if isinstance(payload, dict):
            payload = [payload]
        weather_list = []
        for city, item in zip(TN_MAJOR_CITIES, payload):
            cur = item.get("current", {})
            t_c = cur.get("temperature_2m")
            rh = cur.get("relative_humidity_2m")
            hi_c = compute_heat_index_c(t_c, rh)
            badge, note = classify_heat_risk(t_c, hi_c, rh, city["coastal"])
            weather_list.append(
                {
                    "city": city["name"],
                    "temp": t_c,
                    "feels": cur.get("apparent_temperature"),
                    "hi": hi_c,
                    "humidity": rh,
                    "wind": cur.get("wind_speed_10m"),
                    "badge": badge,
                    "note": note,
                }
            )
        return weather_list
    except Exception:
        return []


# =============================================================================
# 3. ALL 38 TAMIL NADU DISTRICTS MAPPING + COORDINATES FOR HOTSPOT MAP
# =============================================================================
TN_38_DISTRICTS_META = {
    "Ariyalur": {"pat": re.compile(r"(ariyalur|அரியலூர்)", re.I), "lat": 11.1401, "lon": 79.0786},
    "Chengalpattu": {"pat": re.compile(r"(chengalpattu|tambaram|mahabalipuram|mamallapuram|madurantakam|செங்கல்பட்டு|தாம்பரம்)", re.I), "lat": 12.6921, "lon": 79.9756},
    "Chennai": {"pat": re.compile(r"(chennai|ambattur|adyar|anna\s*nagar|t\.?\s*nagar|guindy|egmore|mylapore|perambur|சென்னை|அம்பத்தூர்)", re.I), "lat": 13.0827, "lon": 80.2707},
    "Coimbatore": {"pat": re.compile(r"(coimbatore|kovai|pollachi|mettupalayam|valparai|கோவை|கோயம்புத்தூர்|பொள்ளாச்சி)", re.I), "lat": 11.0168, "lon": 76.9558},
    "Cuddalore": {"pat": re.compile(r"(cuddalore|chidambaram|neyveli|panruti|virudhachalam|கடலூர்|சிதம்பரம்|நெய்வேலி)", re.I), "lat": 11.7480, "lon": 79.7714},
    "Dharmapuri": {"pat": re.compile(r"(dharmapuri|hogenakkal|harur|தர்மபுரி|தருமபுரி)", re.I), "lat": 12.1211, "lon": 78.1582},
    "Dindigul": {"pat": re.compile(r"(dindigul|kodaikanal|palani|oddanchatram|திண்டுக்கல்|பழனி)", re.I), "lat": 10.3624, "lon": 77.9695},
    "Erode": {"pat": re.compile(r"(erode|gobichettipalayam|bhavani|sathyamangalam|ஈரோடு|பவானி)", re.I), "lat": 11.3410, "lon": 77.7172},
    "Kallakurichi": {"pat": re.compile(r"(kallakurichi|ulundurpet|sankarapuram|கள்ளக்குறிச்சி)", re.I), "lat": 11.7384, "lon": 78.9639},
    "Kancheepuram": {"pat": re.compile(r"(kancheepuram|kanchipuram|sriperumbudur|காஞ்சிபுரம்|ஸ்ரீபெரும்புதூர்)", re.I), "lat": 12.8342, "lon": 79.7036},
    "Kanniyakumari": {"pat": re.compile(r"(kanyakumari|kanniyakumari|nagercoil|marthandam|கன்னியாகுமரி|நாகர்கோவில்)", re.I), "lat": 8.0883, "lon": 77.5385},
    "Karur": {"pat": re.compile(r"(karur|kulithalai|கரூர்)", re.I), "lat": 10.9601, "lon": 78.0766},
    "Krishnagiri": {"pat": re.compile(r"(krishnagiri|hosur|கிருஷ்ணகிரி|ஓசூர்)", re.I), "lat": 12.5186, "lon": 78.2137},
    "Madurai": {"pat": re.compile(r"(madurai|melur|thirumangalam|usilampatti|மதுரை)", re.I), "lat": 9.9252, "lon": 78.1198},
    "Mayiladuthurai": {"pat": re.compile(r"(mayiladuthurai|sirkazhi|மயிலாடுதுறை|சீர்காழி)", re.I), "lat": 11.1018, "lon": 79.6526},
    "Nagapattinam": {"pat": re.compile(r"(nagapattinam|velankanni|vedaranyam|நாகப்பட்டினம்)", re.I), "lat": 10.7672, "lon": 79.8449},
    "Namakkal": {"pat": re.compile(r"(namakkal|tiruchengode|rasipuram|நாமக்கல்|திருச்செங்கோடு)", re.I), "lat": 11.2189, "lon": 78.1674},
    "Nilgiris": {"pat": re.compile(r"(nilgiris|ooty|udhagamandalam|coonoor|gudalur|நீலகிரி|ஊட்டி)", re.I), "lat": 11.4102, "lon": 76.6950},
    "Perambalur": {"pat": re.compile(r"(perambalur|பெரம்பலூர்)", re.I), "lat": 11.2342, "lon": 78.8807},
    "Pudukkottai": {"pat": re.compile(r"(pudukkottai|aranthangi|புதுக்கோட்டை)", re.I), "lat": 10.3797, "lon": 78.8208},
    "Ramanathapuram": {"pat": re.compile(r"(ramanathapuram|ramnad|rameswaram|paramakudi|ராமநாதபுரம்|ராமேஸ்வரம்)", re.I), "lat": 9.3639, "lon": 78.8395},
    "Ranipet": {"pat": re.compile(r"(ranipet|arakkonam|arcot|walajah|ராணிப்பேட்டை|அரக்கோணம்)", re.I), "lat": 12.9273, "lon": 79.3330},
    "Salem": {"pat": re.compile(r"(salem|mettur|attur|yercaud|சேலம்|மேட்டூர்)", re.I), "lat": 11.6643, "lon": 78.1460},
    "Sivaganga": {"pat": re.compile(r"(sivaganga|sivagangai|karaikudi|சிவகங்கை|காரைக்குடி)", re.I), "lat": 9.8433, "lon": 78.4809},
    "Tenkasi": {"pat": re.compile(r"(tenkasi|courtallam|sankarankovil|தென்காசி)", re.I), "lat": 8.9594, "lon": 77.3161},
    "Thanjavur": {"pat": re.compile(r"(thanjavur|tanjore|kumbakonam|pattukkottai|தஞ்சாவூர்|கும்பகோணம்)", re.I), "lat": 10.7870, "lon": 79.1378},
    "Theni": {"pat": re.compile(r"(theni|bodinayakanur|periyakulam|cumbum|தேனி)", re.I), "lat": 10.0104, "lon": 77.4768},
    "Thoothukudi": {"pat": re.compile(r"(thoothukudi|tuticorin|kovilpatti|tiruchendur|தூத்துக்குடி|கோவில்பட்டி)", re.I), "lat": 8.7642, "lon": 78.1348},
    "Tiruchirappalli": {"pat": re.compile(r"(tiruchirappalli|trichy|srirangam|manapparai|திருச்சி|திருச்சிராப்பள்ளி)", re.I), "lat": 10.7905, "lon": 78.7047},
    "Tirunelveli": {"pat": re.compile(r"(tirunelveli|nellai|ambasamudram|திருநெல்வேலி|நெல்லை)", re.I), "lat": 8.7139, "lon": 77.7567},
    "Tirupathur": {"pat": re.compile(r"(tirupathur|tirupattur|vaniyambadi|ambur|திருப்பத்தூர்|ஆம்பூர்)", re.I), "lat": 12.4950, "lon": 78.5678},
    "Tiruppur": {"pat": re.compile(r"(tiruppur|tirupur|udumalpet|palladam|திருப்பூர்)", re.I), "lat": 11.1085, "lon": 77.3411},
    "Tiruvallur": {"pat": re.compile(r"(tiruvallur|thiruvallur|avadi|ponneri|gummidipoondi|திருவள்ளூர்|ஆவடி)", re.I), "lat": 13.1438, "lon": 79.9129},
    "Tiruvannamalai": {"pat": re.compile(r"(tiruvannamalai|thiruvannamalai|arni|cheyyar|திருவண்ணாமலை)", re.I), "lat": 12.2253, "lon": 79.0747},
    "Tiruvarur": {"pat": re.compile(r"(tiruvarur|thiruvarur|mannargudi|திருவாரூர்)", re.I), "lat": 10.7725, "lon": 79.6368},
    "Vellore": {"pat": re.compile(r"(vellore|katpadi|gudiyatham|வேலூர்|காட்பாடி)", re.I), "lat": 12.9165, "lon": 79.1325},
    "Viluppuram": {"pat": re.compile(r"(viluppuram|villupuram|tindivanam|விழுப்புரம்|திண்டிவனம்)", re.I), "lat": 11.9401, "lon": 79.4861},
    "Virudhunagar": {"pat": re.compile(r"(virudhunagar|sivakasi|rajapalayam|aruppukkottai|விருதுநகர்|சிவகாசி)", re.I), "lat": 9.5680, "lon": 77.9624},
}


def detect_district_38(text: str) -> str:
    for dist_name, meta in TN_38_DISTRICTS_META.items():
        if meta["pat"].search(text):
            return dist_name
    return "Statewide / Unspecified"


# Simplified Tamil Nadu State & Coastal Reference Outline for Zero-Network Altair Map
TN_OUTLINE_COORDS = [
    (80.27, 13.40), (80.28, 13.08), (80.19, 12.62), (79.98, 12.20),
    (79.83, 11.93), (79.77, 11.75), (79.85, 11.10), (79.85, 10.76),
    (79.88, 10.28), (79.35, 9.95), (79.15, 9.55), (79.31, 9.28),
    (78.84, 9.25), (78.30, 8.95), (78.13, 8.76), (77.90, 8.35),
    (77.54, 8.08), (77.22, 8.32), (77.15, 8.85), (77.32, 9.35),
    (77.25, 9.85), (77.12, 10.35), (76.85, 10.75), (76.68, 11.15),
    (76.45, 11.48), (76.85, 11.72), (77.35, 11.82), (77.78, 12.15),
    (77.82, 12.68), (78.22, 12.82), (78.65, 12.75), (78.95, 13.05),
    (79.45, 13.20), (79.95, 13.38), (80.27, 13.40),
]


# =============================================================================
# 4. ICMR-NIE EPIDEMIOLOGICAL SIGNAL TRIAGE & KEYWORD FILTERS
# =============================================================================
LOCATION_PATTERN = re.compile(
    r"(tamil\s*nadu|\btn\b|chennai|coimbatore|madurai|trichy|tiruchirappalli|"
    r"salem|tirunelveli|vellore|erode|thoothukudi|thanjavur|kancheepuram|"
    r"chengalpattu|tiruppur|dindigul|cuddalore|villupuram|karur|namakkal|"
    r"tiruvallur|ranipet|tirupattur|krishnagiri|dharmapuri|virudhunagar|"
    r"sivaganga|ramanathapuram|pudukkottai|nagapattinam|tiruvarur|mayiladuthurai|"
    r"ariyalur|perambalur|kallakurichi|tiruvannamalai|theni|tenkasi|kanyakumari|"
    r"தமிழ்நாடு|தமிழகம்|சென்னை|கோவை|மதுரை|திருச்சி|சேலம்|வேலூர்|ஈரோடு|திருநெல்வேலி|தஞ்சாவூர்)",
    re.IGNORECASE,
)

HRI_PATTERN = re.compile(
    r"(heat\s*stroke|sun\s*stroke|heat\s*exhaustion|heat\s*cramps|"
    r"heat\s*syncope|heat\s*rash|heat\s*oedema|heat\s*edema|heat\s*tetany|"
    r"heat\s*stress|heat[-\s]related\s*illness|hyperpyrexia|hyperthermia|"
    r"dehydration|oral\s*rehydration|\bors\b|heat\s*wave|extreme\s*heat|"
    r"severe\s*heat|scorching\s*heat|imd\s*heat|heat\s*advisory|heat\s*alert|"
    r"mercury\s*level|4[0-6]\s*°?c|10[4-9]\s*°?f|"
    r"வெப்ப\s*அலை|வெயில்\s*தாக்கம்|சூரிய\s*வெப்பம்|நீர்ச்சத்து\s*குறைபாடு|"
    r"வெயில்\s*பலி|வெப்பத்தாக்கு|அக்னி\s*நட்சத்திரம்|கத்திரி\s*வெயில்|வெயில்|வெப்பம்)",
    re.IGNORECASE,
)

EXCLUDE_PATTERN = re.compile(
    r"(election\s*heat|political\s*heat|heat\s*of\s*the\s*moment|"
    r"auction|\bipl\b|cricket|box\s*office|trailer)",
    re.IGNORECASE,
)

MORTALITY_SIGNAL_PATTERN = re.compile(
    r"(died|death|deaths|fatal|fatality|succumb|killed|claim[s]?\s+life|collapses\s+dead|"
    r"வெயில்\s*பலி|உயிரிழப்பு|உயிரிழந்தார்|பலி|மரணம்)",
    re.IGNORECASE,
)

MORBIDITY_SIGNAL_PATTERN = re.compile(
    r"(hospitali[sz]ed|admitted|faint|fainted|unconscious|heat\s*stroke|sun\s*stroke|"
    r"heat\s*exhaustion|dehydration|oral\s*rehydration|\bors\b|emergency|icu|"
    r"மயக்கம்|மருத்துவமனை|சிகிச்சை|நீர்ச்சத்து\s*குறைபாடு|வெப்பத்தாக்கு)",
    re.IGNORECASE,
)

VULNERABLE_GROUP_PATTERNS = {
    "Children / Schools": re.compile(r"(child|children|infant|student|school|anganwadi|மாணவர்|பள்ளி|குழந்தை)", re.I),
    "Elderly": re.compile(r"(elderly|senior\s*citizen|old\s*age|aged\s*[6-9]\d|முதியவர்)", re.I),
    "Outdoor Workers / Farmers": re.compile(r"(worker|labourer|laborer|farmer|construction|traffic\s*police|delivery|தொழிலாளர்|விவசாயி)", re.I),
    "Pregnant Women": re.compile(r"(pregnant|maternal|antenatal|கர்ப்பிணி)", re.I),
    "Mass Gathering / Event": re.compile(r"(rally|marathon|pilgrim|festival|temple\s*crowd|gathering|கூட்டம்|திருவிழா)", re.I),
}


def classify_epi_signal(title: str, summary: str = ""):
    """Assigns NPCCHH/IHIP event-based surveillance signal category & vulnerable group."""
    text = f"{title} {summary}"
    vuln_hits = [label for label, pat in VULNERABLE_GROUP_PATTERNS.items() if pat.search(text)]
    vuln_str = ", ".join(vuln_hits) if vuln_hits else "General Population"

    if MORTALITY_SIGNAL_PATTERN.search(text):
        return "🔴 Mortality Signal", vuln_str
    if MORBIDITY_SIGNAL_PATTERN.search(text):
        return "🟠 Morbidity / Clinical", vuln_str
    if vuln_hits:
        return "🟡 Vulnerable Group Alert", vuln_str
    return "🔵 Met / Public Advisory", vuln_str


def is_relevant_hri(title: str, summary: str = "") -> bool:
    combined = f"{title} {summary}"
    if EXCLUDE_PATTERN.search(combined):
        return False
    return bool(LOCATION_PATTERN.search(combined) and HRI_PATTERN.search(combined))


# =============================================================================
# 5. UNIFIED TRIPLE-RSS FETCHER (100% SYNCED DAILY + MONTHLY DATA)
# =============================================================================
def build_google_news_rss(query_text: str, lang: str = "en-IN", ceid: str = "IN:en") -> str:
    params = urlencode({"q": query_text, "hl": lang, "gl": "IN", "ceid": ceid})
    host = ".".join(["news", "google", "com"])
    return urlunparse(("https", host, "/rss/search", "", params, ""))


def get_hindu_live_rss() -> str:
    host = ".".join(["www", "thehindu", "com"])
    return urlunparse(("https", host, "/news/national/tamil-nadu/feeder/default.rss", "", "", ""))


@st.cache_data(ttl=1200, show_spinner=False)
def fetch_monthly_surveillance_pool(year: int, month: int):
    """Fetches the full month pool across Triple-RSS so Daily & Monthly views match 100%."""
    last_day = calendar.monthrange(year, month)[1]
    start_dt = datetime(year, month, 1, tzinfo=IST).date()
    today_now = get_live_ist_today()
    end_dt = min(datetime(year, month, last_day, tzinfo=IST).date(), today_now)

    if start_dt > end_dt:
        return pd.DataFrame(), {"Google News (EN)": 0, "Google News (TA)": 0, "The Hindu (TN)": 0}

    date_filter = f"after:{start_dt.strftime('%Y-%m-%d')} before:{(end_dt + timedelta(days=1)).strftime('%Y-%m-%d')}"

    en_q = (
        '("Tamil Nadu" OR Chennai OR Coimbatore OR Madurai OR Trichy) AND '
        '(heatstroke OR "heat stroke" OR sunstroke OR "heat exhaustion" OR '
        'heatwave OR "heat wave" OR dehydration OR "extreme heat") '
        f"{date_filter}"
    )
    ta_q = (
        '("தமிழ்நாடு" OR "சென்னை" OR "கோவை" OR "மதுரை") AND '
        '("வெப்ப அலை" OR "வெயில் தாக்கம்" OR "அக்னி நட்சத்திரம்" OR "கத்திரி வெயில்" OR "வெயில்") '
        f"{date_filter}"
    )
    hindu_site = ".".join(["thehindu", "com"])
    hindu_q = (
        f'site:{hindu_site} ("Tamil Nadu" OR Chennai OR Coimbatore OR Madurai) AND '
        '(heatstroke OR "heat wave" OR heatwave OR sunstroke OR dehydration OR "extreme heat") '
        f"{date_filter}"
    )

    feed_specs = [
        {"name": "Google News (EN)", "lang": "English", "url": build_google_news_rss(en_q, "en-IN", "IN:en")},
        {"name": "Google News (TA)", "lang": "Tamil", "url": build_google_news_rss(ta_q, "ta", "IN:ta")},
        {"name": "The Hindu (TN)", "lang": "English", "url": build_google_news_rss(hindu_q, "en-IN", "IN:en")},
    ]

    if year == today_now.year and month == today_now.month:
        feed_specs.append({"name": "The Hindu (TN)", "lang": "English", "url": get_hindu_live_rss()})

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
    }

    raw_counts = {"Google News (EN)": 0, "Google News (TA)": 0, "The Hindu (TN)": 0}
    seen_titles = set()
    records = []

    for spec in feed_specs:
        try:
            resp = requests.get(spec["url"], headers=headers, timeout=15)
            parsed = feedparser.parse(resp.content)
        except Exception:
            continue

        entries = getattr(parsed, "entries", [])
        raw_counts[spec["name"]] = raw_counts.get(spec["name"], 0) + len(entries)

        for entry in entries:
            title = entry.get("title", "").strip()
            summary = entry.get("summary", "").strip()
            link = entry.get("link", "")
            if not is_relevant_hri(title, summary):
                continue

            title_key = title.lower()
            if title_key in seen_titles:
                continue
            seen_titles.add(title_key)

            pub_struct = entry.get("published_parsed")
            if pub_struct:
                dt_ist = datetime(*pub_struct[:6], tzinfo=timezone.utc).astimezone(IST)
                if dt_ist.year == year and dt_ist.month == month:
                    signal_cat, vuln_grp = classify_epi_signal(title, summary)
                    records.append(
                        {
                            "Date": dt_ist.strftime("%Y-%m-%d"),
                            "Timestamp IST": dt_ist.strftime("%a, %d %b %Y %H:%M IST"),
                            "Signal Category": signal_cat,
                            "District (38)": detect_district_38(f"{title} {summary}"),
                            "Vulnerable Group": vuln_grp,
                            "Headline": title,
                            "Article": link,
                            "Language": spec["lang"],
                            "RSS Source": spec["name"],
                            "Verification Status": "Pending Review",
                            "Epidemiologist Notes": "",
                            "_sort_ts": dt_ist.timestamp(),
                        }
                    )

    df_out = pd.DataFrame(records)
    if not df_out.empty:
        df_out = df_out.sort_values(by="_sort_ts", ascending=False).drop(columns=["_sort_ts"]).reset_index(drop=True)
    return df_out, raw_counts


# =============================================================================
# 6. LIVE WEATHER & HEAT INDEX RISK STRIP AT TOP OF DASHBOARD
# =============================================================================
weather_data = fetch_tn_live_weather()
if weather_data:
    st.caption(
        "🌡️ **Live Environmental Heat-Stress Monitor — Major Tamil Nadu Cities** "
        "(IMD/NCDC Risk Tiers • Updated every 15 min)"
    )
    w_cols = st.columns(len(weather_data))
    for col, w in zip(w_cols, weather_data):
        with col:
            temp_val = f"{w['temp']:.1f}°C" if w["temp"] is not None else "N/A"
            hi_val = f"HI {w['hi']:.1f}°C" if w["hi"] is not None else ""
            hum_val = f"💧 {w['humidity']}% | 💨 {w['wind']} km/h" if w["humidity"] is not None else ""
            st.metric(
                label=f"{w['city']} • {w['badge']}",
                value=temp_val,
                delta=f"{hi_val} • {hum_val}",
                delta_color="off",
                help=w["note"],
            )
    st.divider()

# =============================================================================
# 7. HEADER, CALENDAR NAVIGATION & EPIDEMIOLOGICAL FILTER CONTROLS
# =============================================================================
title_col, nav_col = st.columns([3, 2], vertical_alignment="center")

with title_col:
    st.title("Tamil Nadu Heat-Related Illness News (Triple-RSS)")
    st.caption("ICMR-NIE Event-Based Surveillance (EBS) aligned with MoHFW / NPCCHH / IHIP Guidelines")

with nav_col:
    c1, c2, c3, c4 = st.columns([1, 2, 1, 1], vertical_alignment="bottom")

    with c1:
        if st.button(
            "◀ Prev",
            disabled=st.session_state.selected_date <= one_year_ago,
            use_container_width=True,
        ):
            st.session_state.selected_date -= timedelta(days=1)
            st.rerun()

    with c2:
        picked = st.date_input(
            "Select Date (Last 1 Year)",
            value=st.session_state.selected_date,
            min_value=one_year_ago,
            max_value=today_ist,
            label_visibility="collapsed",
        )
        if picked != st.session_state.selected_date:
            st.session_state.selected_date = picked
            st.rerun()

    with c3:
        if st.button(
            "Next ▶",
            disabled=st.session_state.selected_date >= today_ist,
            use_container_width=True,
        ):
            st.session_state.selected_date += timedelta(days=1)
            st.rerun()

    with c4:
        if st.button(
            "Today",
            disabled=st.session_state.selected_date == today_ist,
            use_container_width=True,
        ):
            st.session_state.selected_date = today_ist
            st.rerun()

sel_year = st.session_state.selected_date.year
sel_month = st.session_state.selected_date.month
selected_iso = st.session_state.selected_date.strftime("%Y-%m-%d")
month_label = st.session_state.selected_date.strftime("%B %Y")

with st.spinner(f"Loading & classifying Triple-RSS surveillance data for {month_label}..."):
    raw_month_df, counts = fetch_monthly_surveillance_pool(sel_year, sel_month)

# Unified Epidemiological Filter Dropdowns (All 38 Districts + Signal Type + Language + Source)
district_options = ["All 38 Districts"] + sorted(list(TN_38_DISTRICTS_META.keys())) + ["Statewide / Unspecified"]
signal_options = [
    "All Signals",
    "🔴 Mortality Signal",
    "🟠 Morbidity / Clinical",
    "🟡 Vulnerable Group Alert",
    "🔵 Met / Public Advisory",
]
lang_options = ["All Languages", "English", "Tamil"]
source_options = ["All Sources", "Google News (EN)", "Google News (TA)", "The Hindu (TN)"]

f_col1, f_col2, f_col3, f_col4 = st.columns([1.4, 1.4, 1.1, 1.2], vertical_alignment="bottom")

with f_col1:
    selected_district = st.selectbox("District (All 38 TN)", district_options, key="global_district_filter")

with f_col2:
    selected_signal = st.selectbox("Epi Signal Category", signal_options, key="global_signal_filter")

with f_col3:
    selected_lang = st.selectbox("Language", lang_options, key="global_lang_filter")

with f_col4:
    selected_source = st.selectbox("RSS Source", source_options, key="global_source_filter")


def filter_surveillance_df(df_in: pd.DataFrame) -> pd.DataFrame:
    if df_in.empty:
        return df_in
    out = df_in.copy()
    if selected_district != "All 38 Districts":
        out = out[out["District (38)"] == selected_district]
    if selected_signal != "All Signals":
        out = out[out["Signal Category"] == selected_signal]
    if selected_lang != "All Languages":
        out = out[out["Language"] == selected_lang]
    if selected_source != "All Sources":
        out = out[out["RSS Source"] == selected_source]
    return out.reset_index(drop=True)


month_df = filter_surveillance_df(raw_month_df)
daily_df = month_df[month_df["Date"] == selected_iso].reset_index(drop=True) if not month_df.empty else pd.DataFrame()

st.caption(
    f"**Selected Date:** {selected_iso} ({len(daily_df)} signals) &nbsp;|&nbsp; "
    f"**{month_label} Total:** {len(month_df)} signals &nbsp;|&nbsp; "
    f"Raw month items scanned — Google News (EN): {counts.get('Google News (EN)', 0)} | "
    f"Google News (TA): {counts.get('Google News (TA)', 0)} | "
    f"The Hindu (TN): {counts.get('The Hindu (TN)', 0)}"
)

# Shared Column Config for Editable Epidemiologist Verification Table
VERIFICATION_COLUMN_CONFIG = {
    "Article": st.column_config.LinkColumn("Article", display_text="Open"),
    "Headline": st.column_config.TextColumn("Headline", width="large", disabled=True),
    "Date": st.column_config.TextColumn("Date", width="small", disabled=True),
    "Timestamp IST": st.column_config.TextColumn("Timestamp IST", width="medium", disabled=True),
    "Signal Category": st.column_config.TextColumn("Signal Category", width="medium", disabled=True),
    "District (38)": st.column_config.TextColumn("District (38)", width="small", disabled=True),
    "Vulnerable Group": st.column_config.TextColumn("Vulnerable Group", width="medium", disabled=True),
    "Language": st.column_config.TextColumn("Language", width="small", disabled=True),
    "RSS Source": st.column_config.TextColumn("RSS Source", width="small", disabled=True),
    "Verification Status": st.column_config.SelectboxColumn(
        "Verification Status",
        options=["Pending Review", "Confirmed HRI", "Under Investigation", "False Positive", "Duplicate"],
        required=True,
        width="medium",
    ),
    "Epidemiologist Notes": st.column_config.TextColumn(
        "Epidemiologist Notes",
        help="Add case verification notes, PHC/hospital details, or remarks",
        width="medium",
    ),
}

# =============================================================================
# 8. DAILY SURVEILLANCE FEED & CLICKABLE MONTHLY EPI-CURVE TABS
# =============================================================================
tab_daily, tab_monthly = st.tabs(
    [
        f"📰 Daily Surveillance Feed ({selected_iso} • {len(daily_df)})",
        f"📈 Monthly Epi-Curve, Map & Hotspots ({month_label} • {len(month_df)})",
    ]
)

with tab_daily:
    if not daily_df.empty:
        st.caption("✏️ *Tip: Click any cell in **Verification Status** or **Epidemiologist Notes** to annotate before exporting.*")
        edited_daily_df = st.data_editor(
            daily_df,
            use_container_width=True,
            hide_index=True,
            column_config=VERIFICATION_COLUMN_CONFIG,
            key=f"daily_editor_{selected_iso}_{selected_district}_{selected_signal}_{selected_lang}_{selected_source}",
        )
        d_csv = edited_daily_df.to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            label="⬇️ Export Verified Daily IHIP Line-List (CSV)",
            data=d_csv,
            file_name=f"ICMR_NIE_TN_HRI_Daily_{selected_iso}.csv",
            mime="text/csv",
        )
    else:
        st.info(
            f"No Heat-Related Illness signals recorded on **{selected_iso}** for current filters. "
            "Switch to the **Monthly Epi-Curve** tab to see all active reporting dates in this month."
        )

with tab_monthly:
    if not month_df.empty:
        mortality_cnt = int((month_df["Signal Category"] == "🔴 Mortality Signal").sum())
        morbidity_cnt = int((month_df["Signal Category"] == "🟠 Morbidity / Clinical").sum())
        vuln_cnt = int((month_df["Signal Category"] == "🟡 Vulnerable Group Alert").sum())
        top_dist = month_df["District (38)"].value_counts().idxmax()
        top_dist_cnt = int(month_df["District (38)"].value_counts().max())

        # CLICKABLE KPI CARDS
        st.caption("👆 **Click any KPI card below to filter the surveillance line-list directly to those signals:**")
        k1, k2, k3, k4, k5 = st.columns(5)

        with k1:
            if st.button(
                f"📊 Total Signals: {len(month_df)}",
                use_container_width=True,
                type="primary" if st.session_state.monthly_kpi_filter == "ALL" else "secondary",
            ):
                st.session_state.monthly_kpi_filter = "ALL"
                st.rerun()

        with k2:
            if st.button(
                f"🔴 Mortality: {mortality_cnt}",
                use_container_width=True,
                type="primary" if st.session_state.monthly_kpi_filter == "MORTALITY" else "secondary",
            ):
                st.session_state.monthly_kpi_filter = "MORTALITY"
                st.rerun()

        with k3:
            if st.button(
                f"🟠 Morbidity: {morbidity_cnt}",
                use_container_width=True,
                type="primary" if st.session_state.monthly_kpi_filter == "MORBIDITY" else "secondary",
            ):
                st.session_state.monthly_kpi_filter = "MORBIDITY"
                st.rerun()

        with k4:
            if st.button(
                f"🟡 Vulnerable: {vuln_cnt}",
                use_container_width=True,
                type="primary" if st.session_state.monthly_kpi_filter == "VULNERABLE" else "secondary",
            ):
                st.session_state.monthly_kpi_filter = "VULNERABLE"
                st.rerun()

        with k5:
            if st.button(
                f"📍 {top_dist}: {top_dist_cnt}",
                use_container_width=True,
                type="primary" if st.session_state.monthly_kpi_filter == "HOTSPOT" else "secondary",
            ):
                st.session_state.monthly_kpi_filter = "HOTSPOT"
                st.rerun()

        # Apply active KPI card filter
        kpi_mode = st.session_state.monthly_kpi_filter
        if kpi_mode == "MORTALITY":
            kpi_filtered_df = month_df[month_df["Signal Category"] == "🔴 Mortality Signal"]
            active_badge = "🔴 Suspected Mortality Signals"
        elif kpi_mode == "MORBIDITY":
            kpi_filtered_df = month_df[month_df["Signal Category"] == "🟠 Morbidity / Clinical"]
            active_badge = "🟠 Clinical / Morbidity Signals"
        elif kpi_mode == "VULNERABLE":
            kpi_filtered_df = month_df[month_df["Signal Category"] == "🟡 Vulnerable Group Alert"]
            active_badge = "🟡 Vulnerable Group Alerts"
        elif kpi_mode == "HOTSPOT":
            kpi_filtered_df = month_df[month_df["District (38)"] == top_dist]
            active_badge = f"📍 Hotspot District: {top_dist}"
        else:
            kpi_filtered_df = month_df
            active_badge = "All Monthly Signals"

        # ---------------------------------------------------------------------
        # EPI-CURVE + ANOMALY SURGE ALERT
        # ---------------------------------------------------------------------
        st.subheader(f"Epidemic Curve & 7-Day Rolling Baseline — {month_label}")
        daily_totals = month_df.groupby("Date").size().sort_index()
        rolling_mean = daily_totals.rolling(window=7, min_periods=1).mean()
        rolling_std = daily_totals.rolling(window=7, min_periods=2).std().fillna(0)
        surge_threshold = rolling_mean + 2 * rolling_std
        surge_days = daily_totals[daily_totals > surge_threshold].index.tolist()

        if surge_days:
            st.warning(
                f"⚠️ **Media Signal Surge Detected (+2 SD above 7-day rolling baseline):** "
                f"{', '.join(surge_days)}"
            )

        epi_pivot = (
            month_df.pivot_table(
                index="Date",
                columns="Signal Category",
                values="Headline",
                aggfunc="count",
                fill_value=0,
            )
            .sort_index()
        )
        st.bar_chart(epi_pivot)

        # ---------------------------------------------------------------------
        # CLICKABLE & EDITABLE SURVEILLANCE LINE-LIST (DRILLDOWN)
        # ---------------------------------------------------------------------
        st.subheader(f"Surveillance Line-List — Filter: {active_badge} ({len(kpi_filtered_df)} items)")

        all_days_label = f"All Matching Days ({len(kpi_filtered_df)} articles)"
        day_counts_map = kpi_filtered_df["Date"].value_counts().to_dict() if not kpi_filtered_df.empty else {}
        sorted_days = sorted(day_counts_map.keys(), reverse=True)
        day_options = [all_days_label] + [
            f"{d} ({day_counts_map[d]} {'article' if day_counts_map[d] == 1 else 'articles'})"
            for d in sorted_days
        ]

        ctrl1, ctrl2 = st.columns([3, 1], vertical_alignment="bottom")
        with ctrl1:
            chosen_option = st.selectbox(
                "Filter Further by Date",
                day_options,
                key=f"monthly_day_select_{sel_year}_{sel_month}_{kpi_mode}_{selected_district}_{selected_signal}_{selected_lang}_{selected_source}",
            )

        if chosen_option == all_days_label or kpi_filtered_df.empty:
            display_month_df = kpi_filtered_df.reset_index(drop=True)
        else:
            target_day_str = chosen_option.split(" ")[0]
            display_month_df = kpi_filtered_df[kpi_filtered_df["Date"] == target_day_str].reset_index(drop=True)

        if not display_month_df.empty:
            edited_month_df = st.data_editor(
                display_month_df,
                use_container_width=True,
                hide_index=True,
                column_config=VERIFICATION_COLUMN_CONFIG,
                key=f"month_editor_{sel_year}_{sel_month}_{kpi_mode}_{chosen_option}",
            )
            with ctrl2:
                m_csv = edited_month_df.to_csv(index=False).encode("utf-8-sig")
                st.download_button(
                    label="⬇️ Export Verified Line-List (CSV)",
                    data=m_csv,
                    file_name=f"ICMR_NIE_TN_HRI_Monthly_{sel_year}_{sel_month:02d}.csv",
                    mime="text/csv",
                    use_container_width=True,
                )
        else:
            st.info(f"No articles in **{active_badge}** for the selected filters.")

        # ---------------------------------------------------------------------
        # 38-DISTRICT SPATIAL HOTSPOT MAP (100% SELF-CONTAINED ALTAIR MAP - NO EXTERNAL TILES)
        # ---------------------------------------------------------------------
        st.divider()
        map_col, rank_col = st.columns([1.15, 1.25], vertical_alignment="top")

        dist_summary = (
            month_df.groupby("District (38)")
            .agg(
                Total_Signals=("Headline", "count"),
                Mortality_Signals=("Signal Category", lambda s: (s == "🔴 Mortality Signal").sum()),
                Morbidity_Signals=("Signal Category", lambda s: (s == "🟠 Morbidity / Clinical").sum()),
                Vulnerable_Alerts=("Signal Category", lambda s: (s == "🟡 Vulnerable Group Alert").sum()),
            )
            .sort_values(by=["Mortality_Signals", "Morbidity_Signals", "Total_Signals"], ascending=False)
            .reset_index()
        )

        with map_col:
            st.subheader("🗺️ Tamil Nadu District Hotspot Map")
            # Build all 38 district background markers + active hotspot bubbles
            bg_districts = [
                {"District": k, "lat": v["lat"], "lon": v["lon"]}
                for k, v in TN_38_DISTRICTS_META.items()
            ]
            bg_df = pd.DataFrame(bg_districts)

            outline_df = pd.DataFrame(
                [{"order": idx, "lon": pt[0], "lat": pt[1]} for idx, pt in enumerate(TN_OUTLINE_COORDS)]
            )

            active_rows = []
            for _, r in dist_summary.iterrows():
                d_name = r["District (38)"]
                if d_name in TN_38_DISTRICTS_META:
                    meta = TN_38_DISTRICTS_META[d_name]
                    if r["Mortality_Signals"] > 0:
                        tier = "🔴 Mortality Signal"
                    elif r["Morbidity_Signals"] > 0:
                        tier = "🟠 Clinical Morbidity"
                    elif r["Vulnerable_Alerts"] > 0:
                        tier = "🟡 Vulnerable Group"
                    else:
                        tier = "🔵 Met / Advisory"
                    active_rows.append(
                        {
                            "District": d_name,
                            "lat": float(meta["lat"]),
                            "lon": float(meta["lon"]),
                            "Total": int(r["Total_Signals"]),
                            "Mortality": int(r["Mortality_Signals"]),
                            "Morbidity": int(r["Morbidity_Signals"]),
                            "Vulnerable": int(r["Vulnerable_Alerts"]),
                            "Tier": tier,
                        }
                    )

            # Layer 1: Tamil Nadu boundary outline
            outline_layer = (
                alt.Chart(outline_df)
                .mark_line(color="#4b5563", strokeWidth=1.8)
                .encode(
                    x=alt.X("lon:Q", scale=alt.Scale(domain=[76.0, 80.8]), axis=None),
                    y=alt.Y("lat:Q", scale=alt.Scale(domain=[7.8, 13.7]), axis=None),
                    order="order:Q",
                )
            )

            # Layer 2: All 38 district headquarters (subtle gray reference dots)
            all_38_layer = (
                alt.Chart(bg_df)
                .mark_circle(size=35, color="#6b7280", opacity=0.45)
                .encode(
                    x=alt.X("lon:Q", scale=alt.Scale(domain=[76.0, 80.8]), axis=None),
                    y=alt.Y("lat:Q", scale=alt.Scale(domain=[7.8, 13.7]), axis=None),
                    tooltip=[alt.Tooltip("District:N", title="District (38)")],
                )
            )

            if active_rows:
                active_df = pd.DataFrame(active_rows)
                color_scale = alt.Scale(
                    domain=[
                        "🔴 Mortality Signal",
                        "🟠 Clinical Morbidity",
                        "🟡 Vulnerable Group",
                        "🔵 Met / Advisory",
                    ],
                    range=["#ef4444", "#f97316", "#eab308", "#3b82f6"],
                )

                bubbles_layer = (
                    alt.Chart(active_df)
                    .mark_circle(opacity=0.88, stroke="#ffffff", strokeWidth=1.5)
                    .encode(
                        x=alt.X("lon:Q", scale=alt.Scale(domain=[76.0, 80.8]), axis=None),
                        y=alt.Y("lat:Q", scale=alt.Scale(domain=[7.8, 13.7]), axis=None),
                        size=alt.Size(
                            "Total:Q",
                            scale=alt.Scale(range=[160, 1400]),
                            legend=alt.Legend(title="Signal Count", orient="bottom-left"),
                        ),
                        color=alt.Color(
                            "Tier:N",
                            scale=color_scale,
                            legend=alt.Legend(title="Highest Severity", orient="bottom-right"),
                        ),
                        tooltip=[
                            alt.Tooltip("District:N", title="District"),
                            alt.Tooltip("Total:Q", title="Total Signals"),
                            alt.Tooltip("Mortality:Q", title="Mortality Signals"),
                            alt.Tooltip("Morbidity:Q", title="Morbidity Signals"),
                            alt.Tooltip("Vulnerable:Q", title="Vulnerable Alerts"),
                            alt.Tooltip("Tier:N", title="Severity Tier"),
                        ],
                    )
                )

                labels_layer = (
                    alt.Chart(active_df)
                    .mark_text(dy=-14, fontSize=11, fontWeight="bold", color="#f3f4f6")
                    .encode(
                        x=alt.X("lon:Q", scale=alt.Scale(domain=[76.0, 80.8]), axis=None),
                        y=alt.Y("lat:Q", scale=alt.Scale(domain=[7.8, 13.7]), axis=None),
                        text="District:N",
                    )
                )

                tn_map_chart = (
                    (outline_layer + all_38_layer + bubbles_layer + labels_layer)
                    .properties(height=460)
                    .configure_view(strokeWidth=0, fill="#16181d")
                )
                st.altair_chart(tn_map_chart, use_container_width=True)
                st.caption("Showing Tamil Nadu state boundary + all 38 districts (hover any bubble or gray dot for district details).")
            else:
                tn_empty_map = (
                    (outline_layer + all_38_layer)
                    .properties(height=460)
                    .configure_view(strokeWidth=0, fill="#16181d")
                )
                st.altair_chart(tn_empty_map, use_container_width=True)
                st.info("No district-specific coordinates matched for this filter.")

        with rank_col:
            st.subheader("🏆 District Hotspot Ranking (All 38 TN)")
            st.dataframe(dist_summary, use_container_width=True, hide_index=True)

    else:
        st.info(
            f"No Heat-Related Illness signals recorded in **{month_label}** "
            f"for filters ({selected_district} | {selected_signal} | {selected_lang} | {selected_source})."
        )
