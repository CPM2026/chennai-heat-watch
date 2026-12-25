# Chennai Heat Health Watch (GitHub Actions + Streamlit Cloud)

## Included Files
- `app.py`: Simple English Streamlit dashboard for Chennai.
- `pipeline.py`: Automated script that fetches IMD/Chennai weather and deduplicated news from Bing News RSS, The Hindu Chennai RSS, Dinamani RSS, and Google News India RSS.
- `requirements.txt`: Required Python dependencies.
- `.github/workflows/daily_chennai.yml`: GitHub Actions workflow scheduled daily at 08:00 AM IST (02:30 UTC).
