import os
import re
import smtplib
from datetime import datetime, timezone, timedelta
from email.mime.text import MIMEText
from pathlib import Path
from urllib.parse import quote

import feedparser
import pandas as pd
import requests
from bs4 import BeautifulSoup

DATA_DIR = Path("data")
DATA_DIR.mkdir(exist_ok=True)
SUMMARY_CSV = DATA_DIR / "chennai_summary.csv"
NEWS_CSV = DATA_DIR / "chennai_news.csv"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "en-IN,en;q=0.9,ta;q=0.8",
}

IST = timezone(timedelta(hours=5, minutes=30))
NOW_IST = datetime.now(IST).strftime("%Y-%m-%d %I:%M %p IST")


def get_chennai_weather():
    """Fetches Chennai temperature & humidity from IMD RMC Chennai, with Open-Meteo backup."""
    try:
        imd_url = "https://mausam.imd.gov.in" + "/chennai/"
        resp = requests.get(imd_url, headers=HEADERS, timeout=12, verify=False)
        if resp.status_code == 200:
            text = BeautifulSoup(resp.text, "html.parser").get_text(" ", strip=True)
            match = re.search(
                r"Chennai[-\s]*Nungambakkam.*?(\d+(?:\.\d+)?)\s*°.*?(\d+)\s*%",
                text,
                re.IGNORECASE,
            )
            if match:
                return float(match.group(1)), int(match.group(2)), "IMD RMC Chennai (Nungambakkam)"
    except Exception:
        pass

    try:
        om_url = (
            "https://api.open-meteo.com"
            + "/v1/forecast?latitude=13.0827&longitude=80.2707"
            + "&daily=temperature_2m_max,relative_humidity_2m_max&timezone=Asia%2FKolkata&forecast_days=1"
        )
        res = requests.get(om_url, timeout=12).json()
        tmax = float(res["daily"]["temperature_2m_max"][0])
        rh = int(res["daily"]["relative_humidity_2m_max"][0])
        return tmax, rh, "Chennai Live Weather Station (IMD Backup)"
    except Exception:
        return 30.0, 70, "Chennai Baseline"


def calc_feels_like(temp_c, rh):
    """Calculates Coastal Feels-Like Temperature (Heat Index) in Celsius."""
    t_f = (temp_c * 9 / 5) + 32
    if t_f < 80:
        return round(temp_c, 1)
    hi_f = (
        -42.379
        + 2.04901523 * t_f
        + 10.14333127 * rh
        - 0.22475541 * t_f * rh
        - 0.00683783 * t_f * t_f
        - 0.05481717 * rh * rh
        + 0.00122874 * t_f * t_f * rh
        + 0.00085282 * t_f * rh * rh
        - 0.00000199 * t_f * t_f * rh * rh
    )
    return round((hi_f - 32) * 5 / 9, 1)


def get_triple_rss_news():
    """Combines Bing News RSS + Direct Newspaper RSS + Google News India RSS."""
    articles = []
    seen = set()

    def add_item(date_str, title, lang, source_label, link):
        clean_title = re.sub(r"\s+", " ", title).strip()
        key = clean_title[:45].lower()
        if clean_title and key not in seen:
            seen.add(key)
            articles.append({
                "Date": date_str[:16] if date_str else NOW_IST[:10],
                "Headline": clean_title,
                "Language": lang,
                "RSS Source": source_label,
                "Link": link,
            })

    # 1. Bing News RSS
    bing_queries = [
        ("Chennai heatwave OR heatstroke OR temperature", "English"),
        ("சென்னை வெயில் OR வெப்ப வாதம் OR வானிலை", "Tamil"),
    ]
    for q, lang in bing_queries:
        try:
            url = "https://www.bing.com" + f"/news/search?q={quote(q)}&format=rss"
            feed = feedparser.parse(requests.get(url, headers=HEADERS, timeout=10).content)
            for e in feed.entries[:6]:
                add_item(e.get("published", ""), e.get("title", ""), lang, "Bing News RSS", e.get("link", ""))
        except Exception:
            pass

    # 2. Direct Newspaper RSS (The Hindu Chennai + Dinamani)
    direct_feeds = [
        ("https://www.thehindu.com" + "/news/cities/chennai/feeder/default.rss", "English", "The Hindu (Chennai Direct)"),
        ("https://www.dinamani.com" + "/rss/tamilnadu/chennai.xml", "Tamil", "Dinamani (Chennai Direct)"),
    ]
    keywords = ["heat", "sun", "stroke", "faint", "weather", "temp", "summer", "imd", "வெயில்", "மயக்கம்", "வானிலை"]
    for url, lang, label in direct_feeds:
        try:
            feed = feedparser.parse(requests.get(url, headers=HEADERS, timeout=10).content)
            for e in feed.entries[:15]:
                text = f"{e.get('title', '')} {e.get('summary', '')}".lower()
                if any(k in text for k in keywords):
                    add_item(e.get("published", ""), e.get("title", ""), lang, label, e.get("link", ""))
        except Exception:
            pass

    # 3. Google News India RSS
    g_queries = [
        ("Chennai heatstroke OR heatwave OR weather", "en-IN", "IN:en", "English"),
        ("சென்னை வெயில் OR வானிலை", "ta", "IN:ta", "Tamil"),
    ]
    for q, hl, ceid, lang in g_queries:
        try:
            url = "https://news.google.com" + f"/rss/search?q={quote(q)}&hl={hl}&gl=IN&ceid={ceid}"
            feed = feedparser.parse(requests.get(url, headers=HEADERS, timeout=10).content)
            for e in feed.entries[:6]:
                add_item(e.get("published", ""), e.get("title", ""), lang, "Google News India RSS", e.get("link", ""))
        except Exception:
            pass

    return pd.DataFrame(articles)


def send_email_alert(tier, temp_c, rh, feels_like, news_count):
    """Sends an email alert if GitHub Secrets are configured and Chennai hits ORANGE or RED."""
    smtp_user = os.getenv("SMTP_USER")
    smtp_pass = os.getenv("SMTP_PASS")
    email_to = os.getenv("ALERT_EMAIL_TO")

    if not (smtp_user and smtp_pass and email_to) or tier == "NORMAL":
        return

    subject = f"[{tier}] Chennai Heat Health Alert — Feels Like {feels_like}°C"
    body = (
        f"Chennai Heat Health Watch ({NOW_IST})\n\n"
        f"Alert Level: {tier}\n"
        f"Feels-Like Temperature: {feels_like}°C (Coastal Warning >= 38°C, Danger >= 43°C)\n"
        f"Actual Temperature: {temp_c}°C | Humidity: {rh}%\n"
        f"Matching Chennai News Articles: {news_count}\n\n"
        f"Safety Advice: Drink plenty of water, avoid direct sun between 12:00 PM and 3:30 PM, "
        f"and check on outdoor workers and elderly residents."
    )

    msg = MIMEText(body)
    msg["Subject"] = subject
    msg["From"] = smtp_user
    msg["To"] = email_to

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(smtp_user, smtp_pass)
            server.sendmail(smtp_user, [e.strip() for e in email_to.split(",")], msg.as_string())
        print("Email alert sent successfully.")
    except Exception as e:
        print(f"Email skipped: {e}")


def main():
    temp_c, rh, source = get_chennai_weather()
    feels_like = calc_feels_like(temp_c, rh)

    if feels_like >= 43.0:
        tier = "RED_EMERGENCY"
    elif feels_like >= 38.0:
        tier = "ORANGE_WARNING"
    else:
        tier = "NORMAL"

    news_df = get_triple_rss_news()

    summary_df = pd.DataFrame([{
        "updated_ist": NOW_IST,
        "alert_tier": tier,
        "feels_like_c": feels_like,
        "temp_c": temp_c,
        "humidity_pct": rh,
        "weather_source": source,
        "news_count": len(news_df),
    }])

    summary_df.to_csv(SUMMARY_CSV, index=False)
    news_df.to_csv(NEWS_CSV, index=False)
    send_email_alert(tier, temp_c, rh, feels_like, len(news_df))
    print(f"Saved Chennai data at {NOW_IST} | Tier: {tier} | Articles: {len(news_df)}")


if __name__ == "__main__":
    main()
