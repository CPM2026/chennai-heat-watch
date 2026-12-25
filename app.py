from pathlib import Path
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Chennai Heat Health Watch", page_icon="☀️", layout="wide")

SUMMARY_CSV = Path("data/chennai_summary.csv")
NEWS_CSV = Path("data/chennai_news.csv")
CHENNAI_COORDS = pd.DataFrame({"lat": [13.0827], "lon": [80.2707]})

st.title("☀️ Chennai Heat Health Watch")
st.write("Automated daily tracking of heat risk, humidity, and local news across **Chennai**.")

if SUMMARY_CSV.exists():
    summary = pd.read_csv(SUMMARY_CSV).iloc[-1].to_dict()
else:
    summary = {
        "updated_ist": "Waiting for first GitHub Action run",
        "alert_tier": "NORMAL",
        "feels_like_c": 32.5,
        "temp_c": 29.0,
        "humidity_pct": 70,
        "weather_source": "IMD Chennai",
        "news_count": 0,
    }

news_df = pd.read_csv(NEWS_CSV) if NEWS_CSV.exists() and NEWS_CSV.stat().st_size > 5 else pd.DataFrame()

st.caption(f"**Last Updated:** {summary.get('updated_ist')} | **Weather Source:** {summary.get('weather_source')}")

tier = summary.get("alert_tier", "NORMAL")
feels_like = float(summary.get("feels_like_c", 0))

if tier == "RED_EMERGENCY":
    st.error(
        f"🚨 **RED ALERT (HIGH DANGER):** Humidity makes it feel like **{feels_like}°C** in Chennai. "
        "Stay indoors between 11:00 AM and 4:00 PM. Hospitals and 108 ambulances are on high alert."
    )
elif tier == "ORANGE_WARNING":
    st.warning(
        f"⚠️ **ORANGE WARNING:** Humidity makes it feel like **{feels_like}°C** in Chennai. "
        "Drink plenty of water, avoid direct afternoon sun, and check on elderly neighbors."
    )
else:
    st.success(
        f"🟢 **NORMAL / WATCH:** It feels like **{feels_like}°C** in Chennai today. "
        "Heat levels are within safe coastal limits. Stay hydrated."
    )

c1, c2, c3, c4 = st.columns(4)
c1.metric("Feels-Like Temp", f"{feels_like} °C", "Includes Humidity")
c2.metric("Actual Max Temp", f"{summary.get('temp_c', '--')} °C")
c3.metric("Humidity", f"{summary.get('humidity_pct', '--')} %")
c4.metric("Chennai News Matches", int(summary.get("news_count", 0)))

st.divider()

left_col, right_col = st.columns([1.6, 1])

with left_col:
    st.subheader("📰 Chennai Weather & Heat News (Triple-RSS)")
    if not news_df.empty:
        st.dataframe(
            news_df,
            column_config={"Link": st.column_config.LinkColumn("Read Full Story")},
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No matching Chennai heat articles logged yet. Run your GitHub Action workflow to populate live news.")

with right_col:
    st.subheader("📍 Chennai Monitoring Zone")
    st.map(CHENNAI_COORDS, zoom=11)
    st.caption(
        "**Chennai Coastal Thresholds:**\n"
        "- **38°C+** Feels-Like = Orange Warning\n"
        "- **43°C+** Feels-Like = Red Emergency"
    )

st.divider()
st.subheader("💡 Simple Tips to Stay Safe")
t1, t2, t3 = st.columns(3)
t1.info("**1. Drink Water Often**\nDrink water, buttermilk, or ORS even if you do not feel thirsty.")
t2.info("**2. Avoid Peak Sun**\nLimit heavy outdoor work or travel between **12:00 PM and 3:30 PM**.")
t3.info("**3. Protect Vulnerable People**\nOutdoor workers, children, and seniors living alone need extra care.")
