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
    page_title="Tamil Nadu Heat-Related Illness News (Triple-RSS)",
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
# 2. LIVE WEATHER STRIP FOR MAJOR TAMIL NADU CITIES (OPEN-METEO)
# =============================================================================
TN_MAJOR_CITIES = [
    {"name": "Chennai", "lat": 13.0827, "lon": 80.2707},
    {"name": "Coimbatore", "lat": 11.0168, "lon": 76.9558},
    {"name": "Madurai", "lat": 9.9252, "lon": 78.1198},
    {"name": "Trichy", "lat": 10.7905, "lon": 78.7047},
    {"name": "Salem", "lat": 11.6643, "lon": 78.1460},
    {"name": "Vellore", "lat": 12.9165, "lon": 79.1325},
]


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
            weather_list.append(
                {
                    "city": city["name"],
                    "temp": cur.get("temperature_2m"),
                    "feels": cur.get("apparent_temperature"),
                    "humidity": cur.get("relative_humidity_2m"),
                    "wind": cur.get("wind_speed_10m"),
                }
            )
        return weather_list
    except Exception:
        return []


# =============================================================================
# 3. STRICT MOHFW / NCDC HEAT-RELATED ILLNESS KEYWORD & DISTRICT FILTERS
# =============================================================================
DISTRICT_PATTERNS = {
    "Chennai": re.compile(r"(chennai|ambattur|tambaram|chengalpattu|kancheepuram|சென்னை|செங்கல்பட்டு)", re.I),
    "Coimbatore": re.compile(r"(coimbatore|kovai|tiruppur|pollachi|கோவை|கோயம்புத்தூர்|திருப்பூர்)", re.I),
    "Madurai": re.compile(r"(madurai|dindigul|theni|மதுரை|திண்டுக்கல்)", re.I),
    "Trichy": re.compile(r"(trichy|tiruchirappalli|karur|perambalur|ariyalur|திருச்சி|கரூர்)", re.I),
    "Salem": re.compile(r"(salem|namakkal|dharmapuri|krishnagiri|சேலம்|நாமக்கல்|தர்மபுரி)", re.I),
    "Vellore": re.compile(r"(vellore|ranipet|tirupattur|tiruvannamalai|வேலூர்|திருவண்ணாமலை)", re.I),
    "Erode": re.compile(r"(erode|gobichettipalayam|ஈரோடு)", re.I),
    "Tirunelveli": re.compile(r"(tirunelveli|nellai|thoothukudi|tuticorin|tenkasi|kanyakumari|திருநெல்வேலி|தூத்துக்குடி)", re.I),
    "Thanjavur": re.compile(r"(thanjavur|tanjore|kumbakonam|nagapattinam|tiruvarur|cuddalore|villupuram|தஞ்சாவூர்|கடலூர்)", re.I),
}

LOCATION_PATTERN = re.compile(
    r"(tamil\s*nadu|\btn\b|chennai|coimbatore|madurai|trichy|tiruchirappalli|"
    r"salem|tirunelveli|vellore|erode|thoothukudi|thanjavur|kancheepuram|"
    r"chengalpattu|tiruppur|dindigul|cuddalore|villupuram|karur|namakkal|"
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


def detect_district(text: str) -> str:
    for dist_name, pattern in DISTRICT_PATTERNS.items():
        if pattern.search(text):
            return dist_name
    return "Statewide / Other"


def is_relevant_hri(title: str, summary: str = "") -> bool:
    combined = f"{title} {summary}"
    if EXCLUDE_PATTERN.search(combined):
        return False
    return bool(LOCATION_PATTERN.search(combined) and HRI_PATTERN.search(combined))


# =============================================================================
# 4. TRIPLE-RSS FETCHER (DAILY & MONTHLY)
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

            district = detect_district(f"{title} {summary}")

            matched_rows.append(
                {
                    "Date": display_date,
                    "District": district,
                    "Headline": title,
                    "Article": link,
                    "Language": feed["lang"],
                    "RSS Source": feed["name"],
                    "_sort_ts": sort_ts,
                }
            )

    matched_rows.sort(key=lambda x: x["_sort_ts"], reverse=True)
    for row in matched_rows:
        row.pop("_sort_ts", None)

    return matched_rows, raw_counts


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_monthly_summary(year: int, month: int):
    """Fetches a month-wide summary of TN HRI articles grouped by IST date."""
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

    urls = [
        build_google_news_rss(en_q, "en-IN", "IN:en"),
        build_google_news_rss(ta_q, "ta", "IN:ta"),
    ]

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
    }

    seen_titles = set()
    records = []

    for url in urls:
        try:
            resp = requests.get(url, headers=headers, timeout=15)
            parsed = feedparser.parse(resp.content)
        except Exception:
            continue

        for entry in getattr(parsed, "entries", []):
            title = entry.get("title", "").strip()
            summary = entry.get("summary", "").strip()
            if not is_relevant_hri(title, summary):
                continue
            if title.lower() in seen_titles:
                continue
            seen_titles.add(title.lower())

            pub_struct = entry.get("published_parsed")
            if pub_struct:
                dt_ist = datetime(*pub_struct[:6], tzinfo=timezone.utc).astimezone(IST)
                if dt_ist.year == year and dt_ist.month == month:
                    records.append(
                        {
                            "Date": dt_ist.strftime("%Y-%m-%d"),
                            "District": detect_district(f"{title} {summary}"),
                            "Headline": title,
                        }
                    )

    return pd.DataFrame(records)


# =============================================================================
# 5. LIVE WEATHER BANNER AT TOP OF DASHBOARD
# =============================================================================
weather_data = fetch_tn_live_weather()
if weather_data:
    st.caption("🌡️ **Live Weather Watch — Major Tamil Nadu Cities (Updated every 15 min)**")
    w_cols = st.columns(len(weather_data))
    for col, w in zip(w_cols, weather_data):
        with col:
            temp_val = f"{w['temp']:.1f}°C" if w["temp"] is not None else "N/A"
            feels_val = f"Feels {w['feels']:.1f}°C" if w["feels"] is not None else ""
            hum_val = f"💧 {w['humidity']}% | 💨 {w['wind']} km/h" if w["humidity"] is not None else ""
            st.metric(
                label=w["city"],
                value=temp_val,
                delta=f"{feels_val} • {hum_val}",
                delta_color="off",
            )
    st.divider()

# =============================================================================
# 6. HEADER, CALENDAR NAVIGATION & FILTER CONTROLS
# =============================================================================
title_col, nav_col = st.columns([3, 2], vertical_alignment="center")

with title_col:
    st.title("Tamil Nadu Heat-Related Illness News (Triple-RSS)")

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

with st.spinner(f"Fetching & filtering Triple-RSS feeds for {selected_iso}..."):
    articles, counts = fetch_triple_rss(selected_iso, is_viewing_today)

# District Filter & CSV Download Bar
district_options = ["All Districts"] + list(DISTRICT_PATTERNS.keys()) + ["Statewide / Other"]
f_col1, f_col2, f_col3 = st.columns([1.5, 3, 1], vertical_alignment="bottom")

with f_col1:
    selected_district = st.selectbox("Filter by District / City", district_options)

filtered_articles = (
    articles
    if selected_district == "All Districts"
    else [a for a in articles if a["District"] == selected_district]
)

with f_col2:
    st.caption(
        f"**Date:** {selected_iso} &nbsp;|&nbsp; "
        f"**Showing:** {len(filtered_articles)} of {len(articles)} matched &nbsp;|&nbsp; "
        f"Raw — EN: {counts.get('Google News (EN)', 0)} | "
        f"TA: {counts.get('Google News (TA)', 0)} | "
        f"The Hindu: {counts.get('The Hindu (TN)', 0)}"
    )

with f_col3:
    if filtered_articles:
        csv_bytes = pd.DataFrame(filtered_articles).to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            label="⬇️ Download CSV",
            data=csv_bytes,
            file_name=f"TN_HRI_News_{selected_iso}.csv",
            mime="text/csv",
            use_container_width=True,
        )

# =============================================================================
# 7. MAIN DAILY NEWS TABLE & MONTHLY SUMMARY VIEW
# =============================================================================
tab_daily, tab_monthly = st.tabs(
    [
        f"📰 Daily Surveillance Feed ({selected_iso})",
        f"📊 Monthly Summary ({st.session_state.selected_date.strftime('%B %Y')})",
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
                "District": st.column_config.TextColumn("District", width="small"),
            },
        )
    else:
        st.info(
            f"No Heat-Related Illness news found for **{selected_iso}** "
            f"({selected_district}). Try selecting 'All Districts' or a summer date (e.g., May 2026)."
        )

with tab_monthly:
    sel_year = st.session_state.selected_date.year
    sel_month = st.session_state.selected_date.month
    month_label = st.session_state.selected_date.strftime("%B %Y")

    with st.spinner(f"Building monthly HRI trend for {month_label}..."):
        month_df = fetch_monthly_summary(sel_year, sel_month)

    if not month_df.empty:
        m1, m2, m3 = st.columns(3)
        m1.metric("Total HRI Articles in Month", len(month_df))
        m2.metric("Active Reporting Days", month_df["Date"].nunique())
        top_dist = month_df["District"].value_counts().idxmax()
        m3.metric("Most Mentioned Region", top_dist)

        st.subheader(f"Daily Article Volume — {month_label}")
        daily_counts = month_df.groupby("Date").size().reset_index(name="Articles")
        st.bar_chart(daily_counts.set_index("Date")["Articles"])

        st.subheader("Breakdown by District / Region")
        dist_counts = month_df["District"].value_counts().reset_index()
        dist_counts.columns = ["District / Region", "Article Count"]
        st.dataframe(dist_counts, use_container_width=True, hide_index=True)
    else:
        st.info(f"No Heat-Related Illness articles recorded across Tamil Nadu in **{month_label}**.")
