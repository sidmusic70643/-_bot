# Google Sheets Setup Guide

Follow these steps to connect the bot to Google Sheets.

---

## Step 1 — Create a Google Cloud Project

1. Go to https://console.cloud.google.com
2. Click **New Project** → name it (e.g. `AccountingBot`) → **Create**
3. Make sure your new project is selected at the top

---

## Step 2 — Enable APIs

1. Go to **APIs & Services → Library**
2. Search **Google Sheets API** → Click it → **Enable**
3. Search **Google Drive API** → Click it → **Enable**

---

## Step 3 — Create a Service Account

1. Go to **APIs & Services → Credentials**
2. Click **+ Create Credentials → Service Account**
3. Name it `accounting-bot` → Click **Create and Continue** → **Done**
4. Click on the service account you just created
5. Go to **Keys** tab → **Add Key → Create new key → JSON**
6. A file downloads (e.g. `accounting-bot-xxxx.json`)
7. **Rename it to `credentials.json`**
8. **Put it in the same folder as `bot.py`**

---

## Step 4 — Create the Google Spreadsheet

1. Go to https://sheets.google.com
2. Click **Blank** to create a new spreadsheet
3. Name it `Accounting Bot Data`
4. Copy the **Spreadsheet ID** from the URL:
   ```
   https://docs.google.com/spreadsheets/d/  >>>THIS_PART<<<  /edit
   ```
   Example: `1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms`

---

## Step 5 — Share Sheet with Service Account

1. Open your spreadsheet
2. Click **Share** (top right)
3. In your `credentials.json`, find the `client_email` field
   - It looks like: `accounting-bot@your-project.iam.gserviceaccount.com`
4. Paste that email into the Share dialog
5. Set permission to **Editor**
6. Click **Send**

---

## Step 6 — Configure the Bot

Open `.env` file (or set environment variables):

```
BOT_TOKEN=your_telegram_bot_token
GOOGLE_CREDS_FILE=credentials.json
SPREADSHEET_ID=your_spreadsheet_id_here
```

Or set directly in your terminal before running:

```bash
set BOT_TOKEN=your_token
set GOOGLE_CREDS_FILE=credentials.json
set SPREADSHEET_ID=1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms
python bot.py
```

---

## Step 7 — Install dependencies & Run

```bash
pip install python-telegram-bot==21.6 gspread==6.1.2 google-auth==2.29.0
python bot.py
```

You should see:
```
Database initialised.
Google Sheets sync: ENABLED
Bot polling...
```

---

## How Sync Works

- Every time a value is entered or edited, the bot **automatically syncs** all data to Google Sheets
- Each user gets their **own tab** named by their User ID
- Tab has **24 columns** covering all fields including auto-calculated values
- Data is never mixed between users

## Sheet Columns

| Column | Field |
|--------|-------|
| Date | Entry date |
| Bank Name | Bank |
| Holder Name | Account holder |
| Last 4 | Last 4 digits |
| Label | L1 or L2 |
| Account Start | Start date |
| Account End | End date |
| Status | Active/Closed |
| Days Active | Days worked |
| INR Credited (i) | Manual |
| Fund Transferred (l) | Manual |
| Cash Withdrawn (m) | Manual |
| INR Withdrawn Auto (j=l+m) | Auto |
| INR Withdrawal Pending Auto (k=i-j) | Auto |
| Cash Converted (o) | Manual |
| Conversion Rate (p) | Global rate |
| Total USDT Converted Auto (r=o/p) | Auto |
| INR Expenses (q) | Manual |
| Expenses to USDT Auto (n=q/t) | Auto |
| USDT Settled (s) | Manual |
| Settlement Rate (t) | Global rate |
| USDT Settlement Pending Auto (u=(i/t)-s) | Auto |
| PNL USDT Auto (v=r-(s+n)) | Auto |
| Holiday | Yes/No |
