import calendar
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode, urlunparse
from zoneinfo import ZoneInfo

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
    # IMD Heatwave threshold: >=40C plains, >=37C coastal; or high Heat Index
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
# 3. ALL 38 TAMIL NADU DISTRICTS MAPPING
# =============================================================================
TN_38_DISTRICTS = {
    "Ariyalur": re.compile(r"(ariyalur|அரியலூர்)", re.I),
    "Chengalpattu": re.compile(r"(chengalpattu|tambaram|mahabalipuram|mamallapuram|madurantakam|செங்கல்பட்டு|தாம்பரம்)", re.I),
    "Chennai": re.compile(r"(chennai|ambattur|adyar|anna\s*nagar|t\.?\s*nagar|guindy|egmore|mylapore|perambur|சென்னை|அம்பத்தூர்)", re.I),
    "Coimbatore": re.compile(r"(coimbatore|kovai|pollachi|mettupalayam|valparai|கோவை|கோயம்புத்தூர்|பொள்ளாச்சி)", re.I),
    "Cuddalore": re.compile(r"(cuddalore|chidambaram|neyveli|panruti|virudhachalam|கடலூர்|சிதம்பரம்|நெய்வேலி)", re.I),
    "Dharmapuri": re.compile(r"(dharmapuri|hogenakkal|harur|தர்மபுரி|தருமபுரி)", re.I),
    "Dindigul": re.compile(r"(dindigul|kodaikanal|palani|oddanchatram|திண்டுக்கல்|பழனி)", re.I),
    "Erode": re.compile(r"(erode|gobichettipalayam|bhavani|sathyamangalam|ஈரோடு|பவானி)", re.I),
    "Kallakurichi": re.compile(r"(kallakurichi|ulundurpet|sankarapuram|கள்ளக்குறிச்சி)", re.I),
    "Kancheepuram": re.compile(r"(kancheepuram|kanchipuram|sriperumbudur|காஞ்சிபுரம்|ஸ்ரீபெரும்புதூர்)", re.I),
    "Kanniyakumari": re.compile(r"(kanyakumari|kanniyakumari|nagercoil|marthandam|கன்னியாகுமரி|நாகர்கோவில்)", re.I),
    "Karur": re.compile(r"(karur|kulithalai|கரூர்)", re.I),
    "Krishnagiri": re.compile(r"(krishnagiri|hosur|கிருஷ்ணகிரி|ஓசூர்)", re.I),
    "Madurai": re.compile(r"(madurai|melur|thirumangalam|usilampatti|மதுரை)", re.I),
    "Mayiladuthurai": re.compile(r"(mayiladuthurai|sirkazhi|மயிலாடுதுறை|சீர்காழி)", re.I),
    "Nagapattinam": re.compile(r"(nagapattinam|velankanni|vedaranyam|நாகப்பட்டினம்)", re.I),
    "Namakkal": re.compile(r"(namakkal|tiruchengode|rasipuram|நாமக்கல்|திருச்செங்கோடு)", re.I),
    "Nilgiris": re.compile(r"(nilgiris|ooty|udhagamandalam|coonoor|gudalur|நீலகிரி|ஊட்டி)", re.I),
    "Perambalur": re.compile(r"(perambalur|பெரம்பலூர்)", re.I),
    "Pudukkottai": re.compile(r"(pudukkottai|aranthangi|புதுக்கோட்டை)", re.I),
    "Ramanathapuram": re.compile(r"(ramanathapuram|ramnad|rameswaram|paramakudi|ராமநாதபுரம்|ராமேஸ்வரம்)", re.I),
    "Ranipet": re.compile(r"(ranipet|arakkonam|arcot|walajah|ராணிப்பேட்டை|அரக்கோணம்)", re.I),
    "Salem": re.compile(r"(salem|mettur|attur|yercaud|சேலம்|மேட்டூர்)", re.I),
    "Sivaganga": re.compile(r"(sivaganga|sivagangai|karaikudi|சிவகங்கை|காரைக்குடி)", re.I),
    "Tenkasi": re.compile(r"(tenkasi|courtallam|sankarankovil|தென்காசி)", re.I),
    "Thanjavur": re.compile(r"(thanjavur|tanjore|kumbakonam|pattukkottai|தஞ்சாவூர்|கும்பகோணம்)", re.I),
    "Theni": re.compile(r"(theni|bodinayakanur|periyakulam|cumbum|தேனி)", re.I),
    "Thoothukudi": re.compile(r"(thoothukudi|tuticorin|kovilpatti|tiruchendur|தூத்துக்குடி|கோவில்பட்டி)", re.I),
    "Tiruchirappalli": re.compile(r"(tiruchirappalli|trichy|srirangam|manapparai|திருச்சி|திருச்சிராப்பள்ளி)", re.I),
    "Tirunelveli": re.compile(r"(tirunelveli|nellai|ambasamudram|திருநெல்வேலி|நெல்லை)", re.I),
    "Tirupathur": re.compile(r"(tirupathur|tirupattur|vaniyambadi|ambur|திருப்பத்தூர்|ஆம்பூர்)", re.I),
    "Tiruppur": re.compile(r"(tiruppur|tirupur|udumalpet|palladam|திருப்பூர்)", re.I),
    "Tiruvallur": re.compile(r"(tiruvallur|thiruvallur|avadi|ponneri|gummidipoondi|திருவள்ளூர்|ஆவடி)", re.I),
    "Tiruvannamalai": re.compile(r"(tiruvannamalai|thiruvannamalai|arni|cheyyar|திருவண்ணாமலை)", re.I),
    "Tiruvarur": re.compile(r"(tiruvarur|thiruvarur|mannargudi|திருவாரூர்)", re.I),
    "Vellore": re.compile(r"(vellore|katpadi|gudiyatham|வேலூர்|காட்பாடி)", re.I),
    "Viluppuram": re.compile(r"(viluppuram|villupuram|tindivanam|விழுப்புரம்|திண்டிவனம்)", re.I),
    "Virudhunagar": re.compile(r"(virudhunagar|sivakasi|rajapalayam|aruppukkottai|விருதுநகர்|சிவகாசி)", re.I),
}


def detect_district_38(text: str) -> str:
    for dist_name, pattern in TN_38_DISTRICTS.items():
        if pattern.search(text):
            return dist_name
    return "Statewide / Unspecified"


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

# Epidemiological Signal Classifiers (NPCCHH / IHIP aligned)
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

    # Detect vulnerable population tags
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
# 5. TRIPLE-RSS FETCHER (DAILY & MONTHLY)
# =============================================================================
def build_google_news_rss(query_text: str, lang: str = "en-IN", ceid: str = "IN:en") -> str:
    params = urlencode({"q": query_text, "hl": lang, "gl": "IN", "ceid": ceid})
    host = ".".join(["news", "google", "com"])
    return urlunparse(("https", host, "/rss/search", "", params, ""))


def get_hindu_live_rss() -> str:
    host = ".".join(["www", "thehindu", "com"])
    return urlunparse(("https", host, "/news/national/tamil-nadu/feeder/default.rss", "", "", ""))


@st.cache_data(ttl=900, show_spinner=False)
def fetch_triple_rss(selected_date_iso: str, is_today: bool):
    sel_dt = datetime.strptime(selected_date_iso, "%Y-%m-%d").date()
    after_iso = (sel_dt - timedelta(days=1)).strftime("%Y-%m-%d")
    before_iso = (sel_dt + timedelta(days=2)).strftime("%Y-%m-%d")
    date_filter = f"after:{after_iso} before:{before_iso}"

    en_q = (
        '("Tamil Nadu" OR Chennai OR Coimbatore OR Madurai OR Trichy OR Salem OR Vellore) AND '
        '(heatstroke OR "heat stroke" OR sunstroke OR "heat exhaustion" OR '
        'heatwave OR "heat wave" OR dehydration OR "extreme heat") '
        f"{date_filter}"
    )

    ta_q = (
        '("தமிழ்நாடு" OR "சென்னை" OR "கோவை" OR "மதுரை" OR "திருச்சி") AND '
        '("வெப்ப அலை" OR "வெயில் தாக்கம்" OR "சூரிய வெப்பம்" OR '
        '"அக்னி நட்சத்திரம்" OR "கத்திரி வெயில்" OR "வெயில்") '
        f"{date_filter}"
    )

    if is_today:
        hindu_url = get_hindu_live_rss()
    else:
        hindu_site = ".".join(["thehindu", "com"])
        hindu_q = (
            f'site:{hindu_site} ("Tamil Nadu" OR Chennai OR Coimbatore OR Madurai) AND '
            '(heatstroke OR "heat wave" OR heatwave OR sunstroke OR dehydration OR "extreme heat") '
            f"{date_filter}"
        )
        hindu_url = build_google_news_rss(hindu_q, lang="en-IN", ceid="IN:en")

    feeds = [
        {"name": "Google News (EN)", "lang": "English", "url": build_google_news_rss(en_q, "en-IN", "IN:en")},
        {"name": "Google News (TA)", "lang": "Tamil", "url": build_google_news_rss(ta_q, "ta", "IN:ta")},
        {"name": "The Hindu (TN)", "lang": "English", "url": hindu_url},
    ]

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
    }

    raw_counts = {}
    matched_rows = []
    seen_titles = set()

    for feed in feeds:
        try:
            resp = requests.get(feed["url"], headers=headers, timeout=15)
            parsed = feedparser.parse(resp.content)
        except Exception as e:
            raw_counts[feed["name"]] = f"Err ({type(e).__name__})"
            continue

        entries = getattr(parsed, "entries", [])
        raw_counts[feed["name"]] = len(entries)

        for entry in entries:
            title = entry.get("title", "").strip()
            summary = entry.get("summary", "").strip()
            link = entry.get("link", "")
            pub_date_raw = entry.get("published", "")

            if not is_relevant_hri(title, summary):
                continue

            pub_struct = entry.get("published_parsed")
            if pub_struct:
                dt_utc = datetime(*pub_struct[:6], tzinfo=timezone.utc)
                dt_ist = dt_utc.astimezone(IST)
                if abs((dt_ist.date() - sel_dt).days) > 1:
                    continue
                display_date = dt_ist.strftime("%a, %d %b %Y %H:%M:%S IST")
                sort_ts = dt_ist.timestamp()
            else:
                display_date = pub_date_raw
                sort_ts = 0.0

            title_key = title.lower()
            if title_key in seen_titles:
                continue
            seen_titles.add(title_key)

            district = detect_district_38(f"{title} {summary}")
            signal_cat, vuln_grp = classify_epi_signal(title, summary)

            matched_rows.append(
                {
                    "Date": display_date,
                    "Signal Category": signal_cat,
                    "District (38)": district,
                    "Vulnerable Group": vuln_grp,
                    "Headline": title,
                    "Article": link,
                    "Language": feed["lang"],
                    "RSS Source": feed["name"],
                    "Verification Status": "Pending Review",
                    "_sort_ts": sort_ts,
                }
            )

    matched_rows.sort(key=lambda x: x["_sort_ts"], reverse=True)
    for row in matched_rows:
        row.pop("_sort_ts", None)

    return matched_rows, raw_counts


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_monthly_summary(year: int, month: int):
    """Fetches a month-wide summary of TN HRI articles with full epidemiological tags."""
    last_day = calendar.monthrange(year, month)[1]
    start_dt = datetime(year, month, 1, tzinfo=IST).date()
    end_dt = min(datetime(year, month, last_day, tzinfo=IST).date(), get_live_ist_today())

    if start_dt > end_dt:
        return pd.DataFrame()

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

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
    }

    seen_titles = set()
    records = []

    for spec in feed_specs:
        try:
            resp = requests.get(spec["url"], headers=headers, timeout=15)
            parsed = feedparser.parse(resp.content)
        except Exception:
            continue

        for entry in getattr(parsed, "entries", []):
            title = entry.get("title", "").strip()
            summary = entry.get("summary", "").strip()
            link = entry.get("link", "")
            if not is_relevant_hri(title, summary):
                continue
            if title.lower() in seen_titles:
                continue
            seen_titles.add(title.lower())

            pub_struct = entry.get("published_parsed")
            if pub_struct:
                dt_ist = datetime(*pub_struct[:6], tzinfo=timezone.utc).astimezone(IST)
                if dt_ist.year == year and dt_ist.month == month:
                    signal_cat, vuln_grp = classify_epi_signal(title, summary)
                    records.append(
                        {
                            "Date": dt_ist.strftime("%Y-%m-%d"),
                            "Signal Category": signal_cat,
                            "District (38)": detect_district_38(f"{title} {summary}"),
                            "Vulnerable Group": vuln_grp,
                            "Headline": title,
                            "Article": link,
                            "Language": spec["lang"],
                            "RSS Source": spec["name"],
                            "Verification Status": "Pending Review",
                        }
                    )

    df_out = pd.DataFrame(records)
    if not df_out.empty:
        df_out = df_out.sort_values(by="Date", ascending=False).reset_index(drop=True)
    return df_out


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
    st.caption("Event-Based Surveillance (EBS) aligned with MoHFW / NPCCHH / IHIP Guidelines")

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

selected_iso = st.session_state.selected_date.strftime("%Y-%m-%d")
is_viewing_today = st.session_state.selected_date == today_ist

with st.spinner(f"Fetching & classifying Triple-RSS surveillance feeds for {selected_iso}..."):
    articles, counts = fetch_triple_rss(selected_iso, is_viewing_today)

# Unified Epidemiological Filter Dropdowns (All 38 Districts + Signal Type + Language + Source)
district_options = ["All 38 Districts"] + sorted(list(TN_38_DISTRICTS.keys())) + ["Statewide / Unspecified"]
signal_options = [
    "All Signals",
    "🔴 Mortality Signal",
    "🟠 Morbidity / Clinical",
    "🟡 Vulnerable Group Alert",
    "🔵 Met / Public Advisory",
]
lang_options = ["All Languages", "English", "Tamil"]
source_options = ["All Sources", "Google News (EN)", "Google News (TA)", "The Hindu (TN)"]

f_col1, f_col2, f_col3, f_col4, f_col5 = st.columns([1.4, 1.4, 1.0, 1.2, 1.1], vertical_alignment="bottom")

with f_col1:
    selected_district = st.selectbox("District (All 38 TN)", district_options, key="global_district_filter")

with f_col2:
    selected_signal = st.selectbox("Epi Signal Category", signal_options, key="global_signal_filter")

with f_col3:
    selected_lang = st.selectbox("Language", lang_options, key="global_lang_filter")

with f_col4:
    selected_source = st.selectbox("RSS Source", source_options, key="global_source_filter")


def apply_filters(rows_list):
    out = rows_list
    if selected_district != "All 38 Districts":
        out = [r for r in out if r.get("District (38)") == selected_district]
    if selected_signal != "All Signals":
        out = [r for r in out if r.get("Signal Category") == selected_signal]
    if selected_lang != "All Languages":
        out = [r for r in out if r.get("Language") == selected_lang]
    if selected_source != "All Sources":
        out = [r for r in out if r.get("RSS Source") == selected_source]
    return out


filtered_articles = apply_filters(articles)

with f_col5:
    if filtered_articles:
        csv_bytes = pd.DataFrame(filtered_articles).to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            label="⬇️ IHIP Line-List CSV",
            data=csv_bytes,
            file_name=f"ICMR_NIE_TN_HRI_LineList_{selected_iso}.csv",
            mime="text/csv",
            use_container_width=True,
        )
    else:
        st.button("⬇️ IHIP Line-List CSV", disabled=True, use_container_width=True)

st.caption(
    f"**Date:** {selected_iso} &nbsp;|&nbsp; "
    f"**Showing:** {len(filtered_articles)} of {len(articles)} matched &nbsp;|&nbsp; "
    f"Raw scanned — Google News (EN): {counts.get('Google News (EN)', 0)} | "
    f"Google News (TA): {counts.get('Google News (TA)', 0)} | "
    f"The Hindu (TN): {counts.get('The Hindu (TN)', 0)}"
)

# =============================================================================
# 8. DAILY SURVEILLANCE FEED & MONTHLY EPI-CURVE SUMMARY TABS
# =============================================================================
tab_daily, tab_monthly = st.tabs(
    [
        f"📰 Daily Surveillance Feed ({selected_iso})",
        f"📈 Monthly Epi-Curve & Hotspots ({st.session_state.selected_date.strftime('%B %Y')})",
    ]
)

with tab_daily:
    if filtered_articles:
        df = pd.DataFrame(filtered_articles)
        st.dataframe(
            df,
            use_container_width=True,
            hide_index=True,
            column_config={
                "Article": st.column_config.LinkColumn("Article", display_text="Open"),
                "Headline": st.column_config.TextColumn("Headline", width="large"),
                "Signal Category": st.column_config.TextColumn("Signal Category", width="medium"),
                "District (38)": st.column_config.TextColumn("District (38)", width="small"),
            },
        )
    else:
        st.info(
            f"No Heat-Related Illness signals found for **{selected_iso}** with current filters "
            f"({selected_district} | {selected_signal} | {selected_lang} | {selected_source})."
        )

with tab_monthly:
    sel_year = st.session_state.selected_date.year
    sel_month = st.session_state.selected_date.month
    month_label = st.session_state.selected_date.strftime("%B %Y")

    with st.spinner(f"Building monthly epidemiological summary for {month_label}..."):
        raw_month_df = fetch_monthly_summary(sel_year, sel_month)

    month_df = raw_month_df.copy()
    if not month_df.empty:
        if selected_district != "All 38 Districts":
            month_df = month_df[month_df["District (38)"] == selected_district]
        if selected_signal != "All Signals":
            month_df = month_df[month_df["Signal Category"] == selected_signal]
        if selected_lang != "All Languages":
            month_df = month_df[month_df["Language"] == selected_lang]
        if selected_source != "All Sources":
            month_df = month_df[month_df["RSS Source"] == selected_source]
        month_df = month_df.reset_index(drop=True)

    if not month_df.empty:
        mortality_cnt = int((month_df["Signal Category"] == "🔴 Mortality Signal").sum())
        morbidity_cnt = int((month_df["Signal Category"] == "🟠 Morbidity / Clinical").sum())
        top_dist = month_df["District (38)"].value_counts().idxmax()

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Total HRI Signals", len(month_df))
        m2.metric("🔴 Suspected Mortality Signals", mortality_cnt)
        m3.metric("🟠 Clinical / Morbidity Signals", morbidity_cnt)
        m4.metric("Top Hotspot District", top_dist)

        st.subheader(f"Epidemic Curve (Daily Signals by Severity) — {month_label}")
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

        # Reliable Day Dropdown for Inspecting & Opening Monthly Articles
        all_days_label = f"All Days in {month_label} ({len(month_df)} articles)"
        day_counts_map = month_df["Date"].value_counts().to_dict()
        sorted_days = sorted(day_counts_map.keys(), reverse=True)
        day_options = [all_days_label] + [
            f"{d} ({day_counts_map[d]} {'article' if day_counts_map[d] == 1 else 'articles'})"
            for d in sorted_days
        ]

        ctrl1, ctrl2 = st.columns([3, 1], vertical_alignment="bottom")
        with ctrl1:
            chosen_option = st.selectbox(
                "Select Day in Month to View Clickable Articles",
                day_options,
                key=f"monthly_day_select_{sel_year}_{sel_month}_{selected_district}_{selected_signal}_{selected_lang}_{selected_source}",
            )

        if chosen_option == all_days_label:
            display_month_df = month_df
        else:
            target_day_str = chosen_option.split(" ")[0]
            display_month_df = month_df[month_df["Date"] == target_day_str].reset_index(drop=True)

        with ctrl2:
            m_csv = display_month_df.to_csv(index=False).encode("utf-8-sig")
            st.download_button(
                label="⬇️ Monthly Line-List CSV",
                data=m_csv,
                file_name=f"ICMR_NIE_TN_HRI_Monthly_{sel_year}_{sel_month:02d}.csv",
                mime="text/csv",
                use_container_width=True,
            )

        st.subheader(f"Clickable Surveillance Line-List ({len(display_month_df)} items)")
        st.dataframe(
            display_month_df,
            use_container_width=True,
            hide_index=True,
            column_config={
                "Article": st.column_config.LinkColumn("Article", display_text="Open"),
                "Headline": st.column_config.TextColumn("Headline", width="large"),
                "Signal Category": st.column_config.TextColumn("Signal Category", width="medium"),
                "District (38)": st.column_config.TextColumn("District (38)", width="small"),
            },
        )

        st.subheader("District Hotspot Ranking (All 38 Tamil Nadu Districts)")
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
        st.dataframe(dist_summary, use_container_width=True, hide_index=True)
    else:
        st.info(
            f"No Heat-Related Illness signals recorded in **{month_label}** "
            f"for filters ({selected_district} | {selected_signal} | {selected_lang} | {selected_source})."
        )
