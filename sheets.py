"""
Google Sheets sync module.
Reads credentials from GOOGLE_CREDS_JSON env var (JSON string) or credentials.json file.
One tab per user_id.
"""
import os
import json
from typing import Optional

try:
    import gspread
    from google.oauth2.service_account import Credentials
    SHEETS_AVAILABLE = True
except ImportError:
    SHEETS_AVAILABLE = False

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

HEADERS = [
    "Date", "Bank Name", "Holder Name", "Last 4", "Label",
    "Account Start", "Account End", "Status", "Days Active",
    "INR Credited (i)",
    "Fund Transferred (l)",
    "Cash Withdrawn (m)",
    "INR Withdrawn Auto (j=l+m)",
    "INR Withdrawal Pending Auto (k=i-j)",
    "Cash Converted (o)",
    "Conversion Rate (p)",
    "Total USDT Converted Auto (r=o/p)",
    "INR Expenses (q)",
    "Expenses to USDT Auto (n=q/t)",
    "Losses USDT (aa)",
    "Total USDT Pending Auto (bb=((i-l)/t)-aa)",
    "Total USDT Settled (s)",
    "Settlement Rate (t)",
    "USDT Settlement Pending Auto (u=bb-s)",
    "PNL USDT Auto (v=r-(s+n))",
    "Holiday",
]


def _spreadsheet_id() -> str:
    return os.getenv("SPREADSHEET_ID", "")


def _get_credentials():
    """
    Load Google credentials.
    Priority:
      1. GOOGLE_CREDS_JSON env var (JSON string — for Railway/cloud)
      2. credentials.json file (for local use)
    """
    if not SHEETS_AVAILABLE:
        return None

    # Option 1: JSON string in environment variable (Railway)
    creds_json = os.getenv("GOOGLE_CREDS_JSON", "")
    if creds_json:
        try:
            info = json.loads(creds_json)
            return Credentials.from_service_account_info(info, scopes=SCOPES)
        except Exception as e:
            print(f"[Sheets] GOOGLE_CREDS_JSON parse error: {e}")
            return None

    # Option 2: credentials.json file (local)
    creds_file = os.getenv("GOOGLE_CREDS_FILE", "credentials.json")
    if os.path.exists(creds_file):
        try:
            return Credentials.from_service_account_file(creds_file, scopes=SCOPES)
        except Exception as e:
            print(f"[Sheets] credentials.json error: {e}")
            return None

    return None


def _get_client():
    creds = _get_credentials()
    if not creds:
        return None
    try:
        return gspread.authorize(creds)
    except Exception as e:
        print(f"[Sheets] Auth error: {e}")
        return None


def is_configured() -> bool:
    if not SHEETS_AVAILABLE or not _spreadsheet_id():
        return False
    # Check if either source of credentials is available
    return bool(os.getenv("GOOGLE_CREDS_JSON", "")) or \
           os.path.exists(os.getenv("GOOGLE_CREDS_FILE", "credentials.json"))


def test_connection() -> tuple:
    if not SHEETS_AVAILABLE:
        return False, "gspread / google-auth not installed."

    if not _spreadsheet_id():
        return False, "SPREADSHEET_ID is not set."

    creds = _get_credentials()
    if not creds:
        return False, (
            "No credentials found.\n"
            "Set GOOGLE_CREDS_JSON env var (paste credentials.json content)\n"
            "OR place credentials.json in the bot folder."
        )

    try:
        client = gspread.authorize(creds)
        spreadsheet = client.open_by_key(_spreadsheet_id())
        return True, f"Connected to: '{spreadsheet.title}'"
    except Exception as e:
        return False, f"Connection failed: {e}"


def _get_or_create_worksheet(client, user_id: str):
    try:
        spreadsheet = client.open_by_key(_spreadsheet_id())
    except Exception as e:
        print(f"[Sheets] Cannot open spreadsheet: {e}")
        return None
    try:
        ws = spreadsheet.worksheet(user_id)
    except gspread.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(title=user_id, rows=1000, cols=len(HEADERS))
        ws.append_row(HEADERS, value_input_option="RAW")
    return ws


def _entry_to_row(e: dict, rates: dict) -> list:
    p = rates.get("conversion_rate", 0) or 0
    t = rates.get("settlement_rate", 0) or 0
    return [
        e.get("entry_date", ""),
        e.get("bank_name", ""),
        e.get("holder_name", ""),
        e.get("last4", ""),
        e.get("label", ""),
        e.get("start_date", ""),
        e.get("end_date", "") or "",
        e.get("status", ""),
        e.get("days_active", 0),
        e.get("i_inr_credited", 0),
        e.get("l_fund_transferred", 0),
        e.get("m_cash_withdrawn", 0),
        e.get("j_inr_withdrawn", 0),
        e.get("k_inr_pending", 0),
        e.get("o_cash_converted", 0),
        p,
        e.get("r_usdt_converted", 0),
        e.get("q_inr_expenses", 0),
        e.get("n_expenses_usdt", 0),
        e.get("aa_losses", 0),
        e.get("bb_total_usdt_pending", 0),
        e.get("s_usdt_settled", 0),
        t,
        e.get("u_usdt_pending", 0),
        e.get("v_pnl", 0),
        "Yes" if e.get("is_holiday") else "No",
    ]


def sync_user(user_id: str, entries: list, rates: dict) -> bool:
    if not is_configured():
        return False
    client = _get_client()
    if not client:
        return False
    try:
        ws = _get_or_create_worksheet(client, user_id)
        if not ws:
            return False
        ws.clear()
        ws.append_row(HEADERS, value_input_option="RAW")
        if entries:
            rows = [_entry_to_row(e, rates) for e in entries]
            ws.append_rows(rows, value_input_option="RAW")
        return True
    except Exception as e:
        print(f"[Sheets] Sync error for {user_id}: {e}")
        return False


def share_spreadsheet(email: str) -> bool:
    if not is_configured():
        return False
    client = _get_client()
    if not client:
        return False
    try:
        spreadsheet = client.open_by_key(_spreadsheet_id())
        spreadsheet.share(email, perm_type="user", role="writer")
        return True
    except Exception as e:
        print(f"[Sheets] Share error: {e}")
        return False
