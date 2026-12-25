# Chennai Heat Health Watch (GitHub Actions + Streamlit Cloud)

## Included Files
- `app.py`: Simple English Streamlit dashboard for Chennai.
- `pipeline.py`: Automated script that fetches IMD/Chennai weather and deduplicated news from Bing News RSS, The Hindu Chennai RSS, Dinamani RSS, and Google News India RSS.
- `requirements.txt`: Required Python dependencies.
- `.github/workflows/daily_chennai.yml`: GitHub Actions workflow scheduled daily at 08:00 AM IST (02:30 UTC).

## Quick Setup
1. Upload all files in this ZIP to a new public GitHub repository.
2. Open the **Actions** tab on GitHub and run **Daily Chennai Heat Health Scan** once to generate the `data/` CSV files.
3. Deploy `app.py` on Streamlit Community Cloud.

*Disclaimer: This is for informational purposes only. For medical advice or diagnosis, consult a professional. AI responses may include mistakes.*
