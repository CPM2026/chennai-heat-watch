import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime, timedelta, timezone
from app import fetch_tn_live_weather, fetch_monthly_surveillance_pool, evaluate_district_risk

IST = timezone(timedelta(hours=5, minutes=30))


def build_digest_html(risk_df, signals_df, now_ist):
    critical = risk_df[risk_df["Risk_Level"] == "Level 3: Critical"]
    alert = risk_df[risk_df["Risk_Level"] == "Level 2: Alert"]

    yesterday_str = (now_ist - timedelta(days=1)).strftime("%Y-%m-%d")
    today_str = now_ist.strftime("%Y-%m-%d")
    recent_signals = (
        signals_df[signals_df["Event_Date"].isin([yesterday_str, today_str])]
        if not signals_df.empty
        else signals_df
    )

    html = f"""
    <html>
    <body style="font-family: Arial, sans-serif; color: #1f2937;">
      <h2 style="color: #991b1b;">ICMR-NIE Tamil Nadu Daily HRI Early-Warning Digest</h2>
      <p><strong>Generated:</strong> {now_ist.strftime('%d %b %Y, %I:%M %p IST')}</p>
      <h3>1. Critical & High-Alert Districts</h3>
      <ul>
        <li><strong>Level 3 (Critical):</strong> {', '.join(critical['District'].tolist()) if not critical.empty else 'None'}</li>
        <li><strong>Level 2 (Alert):</strong> {', '.join(alert['District'].tolist()) if not alert.empty else 'None'}</li>
      </ul>
      <h3>2. Top 5 Hottest Districts (Live Heat Index)</h3>
      <table border="1" cellpadding="6" cellspacing="0" style="border-collapse: collapse;">
        <tr style="background-color: #f3f4f6;">
          <th>District</th><th>Risk Level</th><th>Heat Index (°C)</th><th>Max Temp (°C)</th><th>HRI Signals</th>
        </tr>
    """
    top5 = risk_df.sort_values("Heat_Index_C", ascending=False).head(5)
    for _, r in top5.iterrows():
        html += f"""
        <tr>
          <td>{r['District']}</td>
          <td>{r['Risk_Level']}</td>
          <td>{r['Heat_Index_C']}</td>
          <td>{r['Max_Temp_C']}</td>
          <td>{r['Total_Signals']}</td>
        </tr>
        """
    html += "</table>"

    html += f"<h3>3. Recent OSINT HRI Signals ({yesterday_str} to {today_str})</h3>"
    if recent_signals is None or recent_signals.empty:
        html += "<p>No new HRI media signals captured in the last 24–48 hours.</p>"
    else:
        html += "<ul>"
        for _, s in recent_signals.iterrows():
            html += f"<li><strong>[{s['Signal_Tier']}] {s['District (38)']}:</strong> <a href='{s['Source_URL']}'>{s['Headline']}</a></li>"
        html += "</ul>"

    html += "<hr><p style='font-size: 12px; color: #6b7280;'>Automated NPCCHH / ICMR-NIE Event-Based Surveillance Digest.</p></body></html>"
    return html


def send_email_digest():
    smtp_user = os.getenv("SMTP_USER")
    smtp_pass = os.getenv("SMTP_PASS")
    recipients_raw = os.getenv("ALERT_RECIPIENTS", "")
    recipients = [r.strip() for r in recipients_raw.split(",") if r.strip()]

    now_ist = datetime.now(IST)
    weather_df = fetch_tn_live_weather()
    signals_df = fetch_monthly_surveillance_pool(now_ist.year, now_ist.month)
    risk_df = evaluate_district_risk(weather_df, signals_df)

    html_body = build_digest_html(risk_df, signals_df, now_ist)

    if not smtp_user or not smtp_pass or not recipients:
        print("SMTP credentials or recipients not set. Printing digest preview:")
        print(html_body[:600])
        return

    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"[ICMR-NIE HRI Alert] Tamil Nadu Surveillance Digest - {now_ist.strftime('%d %b %Y')}"
    msg["From"] = smtp_user
    msg["To"] = ", ".join(recipients)
    msg.attach(MIMEText(html_body, "html"))

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(smtp_user, smtp_pass)
        server.sendmail(smtp_user, recipients, msg.as_string())
    print(f"Digest sent successfully to {len(recipients)} recipient(s).")


if __name__ == "__main__":
    send_email_digest()
