import re
import pandas as pd
import streamlit as st

# 1. Keep your existing RSS feed URLs (or swap in the heat-illness Google News URLs)
#    and your existing loop that builds `rows` (a list of dicts with Date, Headline, Language, RSS Source).

HEAT_ILLNESS_PATTERN = re.compile(
    r"\b("
    r"heat[\s-]?stroke|sun[\s-]?stroke|heat[\s-]?exhaustion|heat[\s-]?cramps?|"
    r"heat[\s-]?syncope|heat[\s-]?rash|prickly heat|miliaria|heat[\s-]?fatigue|"
    r"heat[\s-]?stress|heat[\s-]?related illness(?:es)?|heat[\s-]?illness(?:es)?|"
    r"heat[\s-]?injury|heat[\s-]?collapse|heat[\s-]?wave death(?:s)?|heat[\s-]?death(?:s)?|"
    r"heat[\s-]?fatalit(?:y|ies)|heat[\s-]?casualt(?:y|ies)|hyperthermia|"
    r"severe dehydration|heat[\s-]?induced dehydration|died of heat|collapses? due to heat"
    r")\b"
    r"|வெப்பத்\s?தாக்குதல்|வெப்ப\s?வாதம்|சூரிய\s?வாதம்|வெயில்\s?தாக்குதல்"
    r"|வெப்ப\s?சோர்வு|வெப்ப\s?அயற்சி|வெப்ப\s?பிடிப்பு|வேர்க்குரு"
    r"|வெப்பம்\s?தொடர்பான\s?நோய்|வெயிலால்\s?(?:மயக்கம்|உயிரிழப்பு|பாதிப்பு)"
    r"|வெப்பத்தால்\s?(?:மயக்கம்|உயிரிழப்பு|பாதிப்பு)",
    re.IGNORECASE,
)

EXCLUDE_PATTERN = re.compile(
    r"\b("
    r"dengue|malaria|chikungunya|typhoid|cholera|jaundice|leptospirosis|"
    r"flu|influenza|covid|coronavirus|nipah|mpox|tuberculosis|rabies|"
    r"heavy rain|light showers?|cyclone|monsoon|temple|high court|audit|cricket|cinema"
    r")\b",
    re.IGNORECASE,
)

# 2. Paste the filter RIGHT HERE (after `rows` is filled, before `st.dataframe`)
df = pd.DataFrame(rows)

if not df.empty and "Headline" in df.columns:
    headlines = df["Headline"].fillna("")
    mask = headlines.str.contains(HEAT_ILLNESS_PATTERN, na=False) & ~headlines.str.contains(
        EXCLUDE_PATTERN, na=False
    )
    df = df[mask].drop_duplicates(subset=["Headline"]).copy()
    if "Date" in df.columns:
        df["parsed_date"] = pd.to_datetime(df["Date"], errors="coerce", utc=True)
        df = df.sort_values("parsed_date", ascending=False).drop(columns=["parsed_date"])

st.subheader("Chennai Heat-Related Illness News (Triple-RSS)")

if df.empty:
    st.info("No heat-related illness headlines found in the current feeds.")
else:
    st.dataframe(
        df,
        width="stretch",
        hide_index=True,
        column_config={
            "Date": st.column_config.TextColumn("Date", width="small"),
            "Headline": st.column_config.TextColumn("Headline", width="large"),
            "Language": st.column_config.TextColumn("Language", width="small"),
            "RSS Source": st.column_config.TextColumn("RSS Source", width="medium"),
        },
    )
