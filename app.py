import re
from urllib.parse import quote_plus, urlunsplit
import feedparser
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Tamil Nadu Heat-Related Illness News", layout="wide")

en_query = quote_plus(
    '("Tamil Nadu" OR Tamilnadu OR Chennai OR Coimbatore OR Madurai OR Tiruchirappalli '
    'OR Trichy OR Salem OR Tirunelveli OR Vellore OR Erode OR Thoothukudi OR Thanjavur '
    'OR Dindigul OR Tiruppur OR Cuddalore OR Villupuram OR Nagapattinam OR Kanyakumari) '
    '("heat stroke" OR heatstroke OR sunstroke OR "heat exhaustion" '
    'OR "heat related illness" OR "heat illness" OR "heat cramps" OR hyperthermia OR dehydration)'
)
ta_query = quote_plus(
    '(தமிழ்நாடு OR தமிழகம் OR சென்னை OR கோவை OR மதுரை OR திருச்சி OR சேலம் '
    'OR திருநெல்வேலி OR வேலூர் OR ஈரோடு OR தூத்துக்குடி OR தஞ்சாவூர் '
    'OR திண்டுக்கல் OR திருப்பூர் OR கடலூர் OR விழுப்புரம் OR நாகப்பட்டினம் OR கன்னியாகுமரி) '
    '("வெப்பத் தாக்குதல்" OR "வெப்ப வாதம்" OR "சூரிய வாதம்" OR "வெப்ப சோர்வு" OR வேர்க்குரு OR நீரிழப்பு)'
)

GOOGLE_NEWS_HOST = ".".join(["news", "google", "com"])
THE_HINDU_HOST = ".".join(["www", "thehindu", "com"])

EN_RSS_URL = urlunsplit(
    ("https", GOOGLE_NEWS_HOST, "/rss/search", f"q={en_query}&hl=en-IN&gl=IN&ceid=IN:en", "")
)
TA_RSS_URL = urlunsplit(
    ("https", GOOGLE_NEWS_HOST, "/rss/search", f"q={ta_query}&hl=ta&gl=IN&ceid=IN:ta", "")
)
HINDU_RSS_URL = urlunsplit(
    ("https", THE_HINDU_HOST, "/news/national/tamil-nadu/feeder/default.rss", "", "")
)

FEEDS = [
    ("Google News (EN)", "English", EN_RSS_URL, True),
    ("Google News (TA)", "Tamil", TA_RSS_URL, True),
    ("The Hindu (TN)", "English", HINDU_RSS_URL, False),
]

HEAT_ILLNESS_PATTERN = re.compile(
    r"\b("
    r"heat[\s-]?stroke|sun[\s-]?stroke|heat[\s-]?exhaustion|heat[\s-]?cramps?|"
    r"heat[\s-]?syncope|heat[\s-]?rash|prickly heat|miliaria|heat[\s-]?fatigue|"
    r"heat[\s-]?stress|heat[\s-]?related illness(?:es)?|heat[\s-]?illness(?:es)?|"
    r"heat[\s-]?injury|heat[\s-]?collapse|heat[\s-]?wave death(?:s)?|heat[\s-]?death(?:s)?|"
    r"heat[\s-]?fatalit(?:y|ies)|heat[\s-]?casualt(?:y|ies)|hyperthermia|"
    r"dehydration|sunburn|died of heat|collapses? due to heat"
    r")\b"
    r"|வெப்பத்\s?தாக்குதல்|வெப்ப\s?வாதம்|சூரிய\s?வாதம்|வெயில்\s?தாக்குதல்"
    r"|வெப்ப\s?சோர்வு|வெப்ப\s?அயற்சி|வெப்ப\s?பிடிப்பு|வேர்க்குரு"
    r"|நீரிழப்பு|நீர்ச்சத்து\s?குறைபாடு|வெயில்\s?பாதிப்பு"
    r"|வெப்பம்\s?தொடர்பான\s?நோய்|வெயிலால்\s?(?:மயக்கம்|உயிரிழப்பு|பாதிப்பு)"
    r"|வெப்பத்தால்\s?(?:மயக்கம்|உயிரிழப்பு|பாதிப்பு)",
    re.IGNORECASE,
)

EXCLUDE_HEADLINE_PATTERN = re.compile(
    r"\b("
    r"dengue|malaria|chikungunya|typhoid|cholera|jaundice|leptospirosis|"
    r"flu|influenza|covid|coronavirus|nipah|mpox|tuberculosis|rabies|"
    r"temple|high court|audit|cricket|cinema"
    r")\b",
    re.IGNORECASE,
)


@st.cache_data(ttl=900)
def fetch_rows(cache_version=2):
    items = []
    counts = {}
    for source_name, language, url, prefiltered in FEEDS:
        try:
            parsed = feedparser.parse(url, agent="Mozilla/5.0")
            counts[source_name] = len(parsed.entries)
        except Exception as exc:
            counts[source_name] = f"error ({type(exc).__name__})"
            continue
        for entry in parsed.entries:
            items.append(
                {
                    "Date": entry.get("published", ""),
                    "Headline": entry.get("title", "").strip(),
                    "Article": entry.get("link", ""),
                    "Language": language,
                    "RSS Source": source_name,
                    "_prefiltered": prefiltered,
                }
            )
    return items, counts


rows, feed_counts = fetch_rows(cache_version=2)
df = pd.DataFrame(rows)

if not df.empty and "Headline" in df.columns:
    matches_heat = df["_prefiltered"] | df["Headline"].str.contains(
        HEAT_ILLNESS_PATTERN, na=False
    )
    not_excluded = ~df["Headline"].str.contains(EXCLUDE_HEADLINE_PATTERN, na=False)
    df = df[matches_heat & not_excluded].drop_duplicates(subset=["Headline"]).copy()
    if "Date" in df.columns:
        df["parsed_date"] = pd.to_datetime(df["Date"], errors="coerce", utc=True)
        df = df.sort_values("parsed_date", ascending=False).drop(columns=["parsed_date"])
    df = df.drop(columns=["_prefiltered"])

st.subheader("Tamil Nadu Heat-Related Illness News (Triple-RSS)")
st.caption(
    "Raw items fetched — "
    + " | ".join(f"{name}: {count}" for name, count in feed_counts.items())
)

if df.empty:
    st.info("No heat-related illness headlines matched across Tamil Nadu right now.")
else:
    st.dataframe(
        df,
        width="stretch",
        hide_index=True,
        column_config={
            "Date": st.column_config.TextColumn("Date", width="small"),
            "Headline": st.column_config.TextColumn("Headline", width="large"),
            "Article": st.column_config.LinkColumn(
                "Article", display_text="Open", width="small"
            ),
            "Language": st.column_config.TextColumn("Language", width="small"),
            "RSS Source": st.column_config.TextColumn("RSS Source", width="medium"),
        },
    )
