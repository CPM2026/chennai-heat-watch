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
# 2. STRICT MOHFW / NCDC HEAT-RELATED ILLNESS KEYWORD FILTERS
# =============================================================================
LOCATION_PATTERN = re.compile(
    r"(tamil\s*nadu|\btn\b|chennai|coimbatore|madurai|trichy|tiruchirappalli|"
    r"salem|tirunelveli|vellore|erode|thoothukudi|thanjavur|kancheepuram|"
    r"chengalpattu|tiruppur|dindigul|cuddalore|villupuram|karur|namakkal|"
    r"தமிழ்நாடு|தமிழகம்|சென்னை|கோவை|மதுரை|திருச்சி|சேலம்|வேலூர்)",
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


def is_relevant_hri(title: str, summary: str = "") -> bool:
    combined = f"{title} {summary}"
    if EXCLUDE_PATTERN.search(combined):
        return False
    return bool(LOCATION_PATTERN.search(combined) and HRI_PATTERN.search(combined))


# =============================================================================
# 3. TRIPLE-RSS FETCHER (SAFE HOST CONSTRUCTION)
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
    # Pad +/- 1 day in Google search to avoid UTC vs IST boundary misses, then filter exact IST date
    after_iso = (sel_dt - timedelta(days=1)).strftime("%Y-%m-%d")
    before_iso = (sel_dt + timedelta(days=2)).strftime("%Y-%m-%d")
    date_filter = f"after:{after_iso} before:{before_iso}"

    en_q = (
        '("Tamil Nadu" OR Chennai OR Coimbatore OR Madurai OR Trichy) AND '
        '(heatstroke OR "heat stroke" OR sunstroke OR "heat exhaustion" OR '
        'heatwave OR "heat wave" OR dehydration OR "extreme heat") '
        f"{date_filter}"
    )

    ta_q = (
        '("தமிழ்நாடு" OR "சென்னை" OR "கோவை" OR "மதுரை") AND '
        '("வெப்ப அலை" OR "வெயில் தாக்கம்" OR "சூரிய வெப்பம்" OR '
        '"அக்னி நட்சத்திரம்" OR "கத்திரி வெயில்" OR "வெயில்") '
        f"{date_filter}"
    )

    if is_today:
        hindu_url = get_hindu_live_rss()
    else:
        hindu_site = ".".join(["thehindu", "com"])
        hindu_q = (
            f'site:{hindu_site} ("Tamil Nadu" OR Chennai) AND '
            '(heatstroke OR "heat wave" OR heatwave OR sunstroke OR dehydration OR "extreme heat") '
            f"{date_filter}"
        )
        hindu_url = build_google_news_rss(hindu_q, lang="en-IN", ceid="IN:en")

    feeds = [
        {
            "name": "Google News (EN)",
            "lang": "English",
            "url": build_google_news_rss(en_q, lang="en-IN", ceid="IN:en"),
        },
        {
            "name": "Google News (TA)",
            "lang": "Tamil",
            "url": build_google_news_rss(ta_q, lang="ta", ceid="IN:ta"),
        },
        {
            "name": "The Hindu (TN)",
            "lang": "English",
            "url": hindu_url,
        },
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

            # Convert UTC published_parsed to IST date for exact calendar matching
            pub_struct = entry.get("published_parsed")
            if pub_struct:
                dt_utc = datetime(*pub_struct[:6], tzinfo=timezone.utc)
                dt_ist = dt_utc.astimezone(IST)
                # Allow +/- 1 day tolerance around selected date due to feed re-indexing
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

            matched_rows.append(
                {
                    "Date": display_date,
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


# =============================================================================
# 4. STREAMLIT UI & CALENDAR NAVIGATION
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

st.caption(
    f"**Date:** {selected_iso} &nbsp;|&nbsp; "
    f"**Matched HRI Articles:** {len(articles)} &nbsp;|&nbsp; "
    f"Raw items fetched — Google News (EN): {counts.get('Google News (EN)', 0)} | "
    f"Google News (TA): {counts.get('Google News (TA)', 0)} | "
    f"The Hindu (TN): {counts.get('The Hindu (TN)', 0)}"
)

if articles:
    df = pd.DataFrame(articles)
    st.dataframe(
        df,
        use_container_width=True,
        hide_index=True,
        column_config={
            "Article": st.column_config.LinkColumn("Article", display_text="Open"),
            "Headline": st.column_config.TextColumn("Headline", width="large"),
        },
    )
else:
    st.info(
    f"No Heat-Related Illness news found in Tamil Nadu for {selected_iso}. "
    "Try clicking the calendar to select a summer date (e.g., May 2026) to test historical results."
    )
