import sqlite3
import hashlib
from datetime import date, datetime
from typing import Optional

DB_PATH = "accounting.db"


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = sqlite3.connect(DB_PATH)  # plain connection for schema setup
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id      TEXT NOT NULL UNIQUE,
            password     TEXT NOT NULL,
            telegram_id  INTEGER,
            created_at   TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS accounts (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            owner        TEXT NOT NULL,
            bank_name    TEXT NOT NULL,
            holder_name  TEXT NOT NULL,
            last4        TEXT NOT NULL,
            label        TEXT NOT NULL DEFAULT 'L1',
            start_date   TEXT NOT NULL,
            end_date     TEXT,
            status       TEXT NOT NULL DEFAULT 'active',
            days_active  INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS entries (
            id                    INTEGER PRIMARY KEY AUTOINCREMENT,
            account_id            INTEGER NOT NULL,
            owner                 TEXT NOT NULL,
            entry_date            TEXT NOT NULL,
            is_holiday            INTEGER NOT NULL DEFAULT 0,
            i_inr_credited        REAL NOT NULL DEFAULT 0,
            l_fund_transferred    REAL NOT NULL DEFAULT 0,
            m_cash_withdrawn      REAL NOT NULL DEFAULT 0,
            o_cash_converted      REAL NOT NULL DEFAULT 0,
            q_inr_expenses        REAL NOT NULL DEFAULT 0,
            s_usdt_settled        REAL NOT NULL DEFAULT 0,
            aa_losses             REAL NOT NULL DEFAULT 0,
            k_inr_pending         REAL NOT NULL DEFAULT 0,
            u_usdt_pending        REAL NOT NULL DEFAULT 0,
            j_inr_withdrawn       REAL NOT NULL DEFAULT 0,
            n_expenses_usdt       REAL NOT NULL DEFAULT 0,
            r_usdt_converted      REAL NOT NULL DEFAULT 0,
            bb_total_usdt_pending REAL NOT NULL DEFAULT 0,
            v_pnl                 REAL NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS rates (
            owner             TEXT PRIMARY KEY,
            conversion_rate   REAL NOT NULL DEFAULT 0,
            settlement_rate   REAL NOT NULL DEFAULT 0,
            updated_at        TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS sessions (
            telegram_id  INTEGER PRIMARY KEY,
            user_id      TEXT NOT NULL,
            created_at   TEXT NOT NULL
        );
    """)
    conn.commit()

    # Add new columns if upgrading from older DB
    for col, default in [
        ("aa_losses", "0"),
        ("bb_total_usdt_pending", "0"),
    ]:
        try:
            conn.execute(
                f"ALTER TABLE entries ADD COLUMN {col} REAL NOT NULL DEFAULT {default}"
            )
            conn.commit()
        except Exception:
            pass

    conn.close()



# ── Auth ──────────────────────────────────────────────────────────────────────

def _hash(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


def create_user(user_id: str, password: str, telegram_id: int) -> tuple:
    if not user_id.isalnum():
        return False, "User ID must be alphanumeric only (no symbols)."
    if len(user_id) < 6:
        return False, "User ID must be at least 6 characters."
    if len(password) < 6:
        return False, "Password must be at least 6 characters."
    conn = get_conn()
    exists = conn.execute("SELECT 1 FROM users WHERE user_id=?", (user_id,)).fetchone()
    if exists:
        conn.close()
        return False, "User ID already taken. Choose another."
    conn.execute(
        "INSERT INTO users (user_id, password, telegram_id, created_at) VALUES (?,?,?,?)",
        (user_id, _hash(password), telegram_id, datetime.now().isoformat())
    )
    conn.execute("INSERT OR IGNORE INTO rates (owner) VALUES (?)", (user_id,))
    conn.commit()
    conn.close()
    save_session(telegram_id, user_id)
    return True, "Account created successfully."


def login_user(user_id: str, password: str) -> tuple:
    # Admin login (not stored in DB)
    if verify_admin(user_id, password):
        return True, "ok"
    if user_id == ADMIN_ID and password != ADMIN_PASS:
        return False, "wrong_password"
    if user_id == ADMIN_ID:
        return False, "wrong_password"
    conn = get_conn()
    row = conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
    conn.close()
    if not row:
        return False, "user_not_found"
    if row["password"] != _hash(password):
        return False, "wrong_password"
    return True, "ok"


# ── Sessions (persistent login) ───────────────────────────────────────────────

def save_session(telegram_id: int, user_id: str):
    conn = get_conn()
    conn.execute("""
        INSERT OR REPLACE INTO sessions (telegram_id, user_id, created_at)
        VALUES (?, ?, ?)
    """, (telegram_id, user_id, datetime.now().isoformat()))
    conn.commit()
    conn.close()


def get_session(telegram_id: int) -> Optional[str]:
    """Returns user_id if a valid session exists, else None."""
    conn = get_conn()
    row = conn.execute(
        "SELECT user_id FROM sessions WHERE telegram_id=?", (telegram_id,)
    ).fetchone()
    conn.close()
    if not row:
        return None
    # Verify user still exists
    conn = get_conn()
    user = conn.execute("SELECT 1 FROM users WHERE user_id=?", (row["user_id"],)).fetchone()
    conn.close()
    return row["user_id"] if user else None


def delete_session(telegram_id: int):
    conn = get_conn()
    conn.execute("DELETE FROM sessions WHERE telegram_id=?", (telegram_id,))
    conn.commit()
    conn.close()


def update_telegram_id(user_id: str, telegram_id: int):
    conn = get_conn()
    conn.execute("UPDATE users SET telegram_id=? WHERE user_id=?", (telegram_id, user_id))
    conn.commit()
    conn.close()


# ── Rates ─────────────────────────────────────────────────────────────────────

def get_rates(owner: str) -> dict:
    conn = get_conn()
    r = conn.execute("SELECT * FROM rates WHERE owner=?", (owner,)).fetchone()
    if not r:
        conn.execute("INSERT OR IGNORE INTO rates (owner) VALUES (?)", (owner,))
        conn.commit()
        r = conn.execute("SELECT * FROM rates WHERE owner=?", (owner,)).fetchone()
    conn.close()
    return dict(r) if r else {"conversion_rate": 0, "settlement_rate": 0}


def set_rate(owner: str, field: str, value: float):
    if field not in ("conversion_rate", "settlement_rate"):
        return
    conn = get_conn()
    conn.execute(
        f"UPDATE rates SET {field}=?, updated_at=? WHERE owner=?",
        (value, datetime.now().isoformat(), owner)
    )
    conn.commit()
    conn.close()
    _recalc_all_today(owner)


def _recalc_all_today(owner: str):
    conn = get_conn()
    today = today_str()
    rows = conn.execute(
        "SELECT * FROM entries WHERE owner=? AND entry_date=?", (owner, today)
    ).fetchall()
    rates = get_rates(owner)
    p = rates["conversion_rate"] or 0
    t = rates["settlement_rate"] or 0
    for row in rows:
        e = dict(row)
        calc = _recalculate(e, p, t)
        conn.execute("""
            UPDATE entries SET
                j_inr_withdrawn=?, k_inr_pending=?, n_expenses_usdt=?,
                r_usdt_converted=?, bb_total_usdt_pending=?, u_usdt_pending=?, v_pnl=?
            WHERE id=?
        """, (calc["j_inr_withdrawn"], calc["k_inr_pending"], calc["n_expenses_usdt"],
              calc["r_usdt_converted"], calc["bb_total_usdt_pending"],
              calc["u_usdt_pending"], calc["v_pnl"], e["id"]))
    conn.commit()
    conn.close()


# ── Helpers ───────────────────────────────────────────────────────────────────

def today_str() -> str:
    return date.today().isoformat()


def _recalculate(e: dict, p: float, t: float) -> dict:
    i  = e.get("i_inr_credited", 0) or 0
    l  = e.get("l_fund_transferred", 0) or 0
    m  = e.get("m_cash_withdrawn", 0) or 0
    o  = e.get("o_cash_converted", 0) or 0
    q  = e.get("q_inr_expenses", 0) or 0
    s  = e.get("s_usdt_settled", 0) or 0
    aa = e.get("aa_losses", 0) or 0

    j  = l + m
    k  = i - j
    r  = (o / p) if p else 0
    n  = (q / t) if t else 0
    bb = (((i - l) / t) - aa) if t else 0   # Total USDT Pending
    u  = bb - s                               # USDT Settlement Pending
    v  = r - (s + n)                          # PNL

    return {**e,
            "j_inr_withdrawn": j, "k_inr_pending": k,
            "r_usdt_converted": r, "n_expenses_usdt": n,
            "bb_total_usdt_pending": bb, "u_usdt_pending": u, "v_pnl": v}


def apply_calc(current: float, expr: str) -> Optional[float]:
    expr = expr.strip()
    try:
        if expr.startswith("+"):   return current + float(expr[1:])
        elif expr.startswith("-"): return current - float(expr[1:])
        elif expr.startswith("*"): return current * float(expr[1:])
        elif expr.startswith("/"):
            d = float(expr[1:])
            return (current / d) if d else None
        else: return float(expr)
    except (ValueError, ZeroDivisionError):
        return None


# ── Accounts ──────────────────────────────────────────────────────────────────

def create_account(owner: str, bank_name, holder_name, last4, label) -> int:
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        "INSERT INTO accounts (owner,bank_name,holder_name,last4,label,start_date,status,days_active)"
        " VALUES (?,?,?,?,?,?,'active',0)",
        (owner, bank_name, holder_name, last4, label, today_str())
    )
    aid = c.lastrowid
    conn.commit()
    conn.close()
    return aid


def get_account(aid: int) -> Optional[dict]:
    conn = get_conn()
    r = conn.execute("SELECT * FROM accounts WHERE id=?", (aid,)).fetchone()
    conn.close()
    return dict(r) if r else None


def get_active_accounts(owner: str) -> list:
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM accounts WHERE owner=? AND status='active' ORDER BY id DESC", (owner,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def close_account(aid: int):
    conn = get_conn()
    conn.execute("UPDATE accounts SET status='closed', end_date=? WHERE id=?", (today_str(), aid))
    conn.commit()
    conn.close()


def update_account_meta(aid: int, field: str, value: str) -> bool:
    allowed = {"bank_name", "holder_name", "last4", "label", "start_date", "end_date"}
    if field not in allowed:
        return False
    conn = get_conn()
    conn.execute(f"UPDATE accounts SET {field}=? WHERE id=?", (value, aid))
    conn.commit()
    conn.close()
    return True


def _refresh_days_active(aid: int):
    conn = get_conn()
    conn.execute("""
        UPDATE accounts SET days_active=(
            SELECT COUNT(DISTINCT entry_date) FROM entries
            WHERE account_id=? AND is_holiday=0
        ) WHERE id=?
    """, (aid, aid))
    conn.commit()
    conn.close()


# ── Entries ───────────────────────────────────────────────────────────────────

MANUAL_FIELDS = {
    "i_inr_credited", "l_fund_transferred", "m_cash_withdrawn",
    "o_cash_converted", "q_inr_expenses", "s_usdt_settled", "aa_losses",
}
ALL_EDITABLE = MANUAL_FIELDS | {"k_inr_pending", "u_usdt_pending"}
OPTIONAL_FIELDS = {"l_fund_transferred", "q_inr_expenses"}


def get_or_create_today_entry(aid: int, owner: str) -> dict:
    conn = get_conn()
    today = today_str()
    row = conn.execute(
        "SELECT * FROM entries WHERE account_id=? AND entry_date=?", (aid, today)
    ).fetchone()
    if row:
        conn.close()
        return dict(row)
    conn.execute(
        "INSERT INTO entries (account_id, owner, entry_date) VALUES (?,?,?)",
        (aid, owner, today)
    )
    conn.commit()
    row = conn.execute(
        "SELECT * FROM entries WHERE account_id=? AND entry_date=?", (aid, today)
    ).fetchone()
    conn.close()
    _refresh_days_active(aid)
    return dict(row)


def get_entry(eid: int) -> Optional[dict]:
    conn = get_conn()
    r = conn.execute("SELECT * FROM entries WHERE id=?", (eid,)).fetchone()
    conn.close()
    return dict(r) if r else None


def get_entry_by_account_date(aid: int, entry_date: str) -> Optional[dict]:
    conn = get_conn()
    r = conn.execute(
        "SELECT * FROM entries WHERE account_id=? AND entry_date=?", (aid, entry_date)
    ).fetchone()
    conn.close()
    return dict(r) if r else None


def get_entries_for_account(aid: int) -> list:
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM entries WHERE account_id=? ORDER BY entry_date ASC", (aid,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_entry_field(eid: int, field: str, value: float, owner: str = None) -> bool:
    if field not in ALL_EDITABLE:
        return False
    conn = get_conn()
    conn.execute(f"UPDATE entries SET {field}=? WHERE id=?", (value, eid))
    conn.commit()
    if field in MANUAL_FIELDS:
        row = dict(conn.execute("SELECT * FROM entries WHERE id=?", (eid,)).fetchone())
        _owner = owner or row.get("owner", "")
        rates = get_rates(_owner)
        calc = _recalculate(row, rates["conversion_rate"] or 0, rates["settlement_rate"] or 0)
        conn.execute("""
            UPDATE entries SET
                j_inr_withdrawn=?, k_inr_pending=?, n_expenses_usdt=?,
                r_usdt_converted=?, bb_total_usdt_pending=?, u_usdt_pending=?, v_pnl=?
            WHERE id=?
        """, (calc["j_inr_withdrawn"], calc["k_inr_pending"], calc["n_expenses_usdt"],
              calc["r_usdt_converted"], calc["bb_total_usdt_pending"],
              calc["u_usdt_pending"], calc["v_pnl"], eid))
        conn.commit()
    conn.close()
    return True


def update_entry_date(eid: int, new_date: str):
    conn = get_conn()
    conn.execute("UPDATE entries SET entry_date=? WHERE id=?", (new_date, eid))
    conn.commit()
    conn.close()


def clear_pending(eid: int, ptype: str, owner: str = None) -> bool:
    entry = get_entry(eid)
    if not entry:
        return False
    if ptype == "inr":
        update_entry_field(eid, "i_inr_credited", entry.get("j_inr_withdrawn", 0) or 0, owner)
    elif ptype == "usdt":
        new_s = (entry.get("s_usdt_settled", 0) or 0) + (entry.get("u_usdt_pending", 0) or 0)
        update_entry_field(eid, "s_usdt_settled", new_s, owner)
    return True


def finish_work(aid: int, owner: str) -> dict:
    entry = get_or_create_today_entry(aid, owner)
    is_holiday = all((entry.get(f) or 0) == 0 for f in MANUAL_FIELDS)
    conn = get_conn()
    conn.execute("UPDATE entries SET is_holiday=? WHERE id=?",
                 (1 if is_holiday else 0, entry["id"]))
    conn.commit()
    conn.close()
    _refresh_days_active(aid)
    return get_entry(entry["id"])


# ── Aggregates ────────────────────────────────────────────────────────────────

def get_account_totals(aid: int) -> dict:
    conn = get_conn()
    r = conn.execute("""
        SELECT
            COALESCE(SUM(i_inr_credited),0)       as total_i,
            COALESCE(SUM(l_fund_transferred),0)   as total_l,
            COALESCE(SUM(m_cash_withdrawn),0)     as total_m,
            COALESCE(SUM(o_cash_converted),0)     as total_o,
            COALESCE(SUM(q_inr_expenses),0)       as total_q,
            COALESCE(SUM(s_usdt_settled),0)       as total_s,
            COALESCE(SUM(aa_losses),0)            as total_aa,
            COALESCE(SUM(j_inr_withdrawn),0)      as total_j,
            COALESCE(SUM(k_inr_pending),0)        as total_k,
            COALESCE(SUM(n_expenses_usdt),0)      as total_n,
            COALESCE(SUM(r_usdt_converted),0)     as total_r,
            COALESCE(SUM(bb_total_usdt_pending),0)as total_bb,
            COALESCE(SUM(u_usdt_pending),0)       as total_u,
            COALESCE(SUM(v_pnl),0)               as total_v,
            COUNT(*)                               as entry_count
        FROM entries WHERE account_id=?
    """, (aid,)).fetchone()
    conn.close()
    return dict(r) if r else {}


def get_accounts_by_date(owner: str, search_date: str) -> list:
    conn = get_conn()
    rows = conn.execute("""
        SELECT DISTINCT a.*, e.id as entry_id, e.is_holiday,
               e.v_pnl, e.i_inr_credited, e.r_usdt_converted, e.s_usdt_settled
        FROM accounts a JOIN entries e ON e.account_id=a.id
        WHERE a.owner=? AND e.entry_date=?
        ORDER BY a.label, a.id
    """, (owner, search_date)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def search_by_date(owner: str, search_date: str) -> list:
    conn = get_conn()
    rows = conn.execute("""
        SELECT e.*, a.bank_name, a.holder_name, a.last4, a.label, a.status
        FROM entries e JOIN accounts a ON e.account_id=a.id
        WHERE a.owner=? AND e.entry_date=? ORDER BY a.label, a.id
    """, (owner, search_date)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def search_by_last4(owner: str, last4: str) -> list:
    conn = get_conn()
    rows = conn.execute("""
        SELECT a.*, COALESCE(SUM(e.v_pnl),0) as total_pnl, COUNT(e.id) as entry_count
        FROM accounts a LEFT JOIN entries e ON e.account_id=a.id
        WHERE a.owner=? AND a.last4=?
        GROUP BY a.id ORDER BY a.id DESC
    """, (owner, last4)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_all_entries_for_sheet(owner: str) -> list:
    conn = get_conn()
    rows = conn.execute("""
        SELECT e.*, a.bank_name, a.holder_name, a.last4, a.label,
               a.start_date, a.end_date, a.status, a.days_active
        FROM entries e JOIN accounts a ON e.account_id=a.id
        WHERE a.owner=? ORDER BY e.entry_date ASC, a.id ASC
    """, (owner,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]



# ── Admin ─────────────────────────────────────────────────────────────────────

ADMIN_ID   = "Admin"
ADMIN_PASS = "Rhythm@7064377143#"


def is_admin(user_id: str) -> bool:
    return user_id == ADMIN_ID


def verify_admin(user_id: str, password: str) -> bool:
    return user_id == ADMIN_ID and password == ADMIN_PASS


def get_all_users() -> list:
    conn = get_conn()
    rows = conn.execute("SELECT * FROM users ORDER BY created_at DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def delete_user_and_data(user_id: str):
    """Delete user, all their accounts, entries, rates and session."""
    conn = get_conn()
    # Get all account IDs for this user
    acc_ids = [r[0] for r in conn.execute(
        "SELECT id FROM accounts WHERE owner=?", (user_id,)
    ).fetchall()]
    for aid in acc_ids:
        conn.execute("DELETE FROM entries WHERE account_id=?", (aid,))
    conn.execute("DELETE FROM accounts WHERE owner=?", (user_id,))
    conn.execute("DELETE FROM rates WHERE owner=?", (user_id,))
    conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
    conn.execute("DELETE FROM users WHERE user_id=?", (user_id,))
    conn.commit()
    conn.close()


def get_all_sessions() -> list:
    conn = get_conn()
    rows = conn.execute("SELECT * FROM sessions").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def nuke_all_data():
    """Delete ALL data from all tables. Admin failsafe only."""
    conn = get_conn()
    conn.executescript("""
        DELETE FROM entries;
        DELETE FROM accounts;
        DELETE FROM rates;
        DELETE FROM sessions;
        DELETE FROM users;
    """)
    conn.commit()
    conn.close()


def get_active_accounts_for_user(user_id: str) -> list:
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM accounts WHERE owner=? AND status='active' ORDER BY id DESC",
        (user_id,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_all_accounts_for_user(user_id: str) -> list:
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM accounts WHERE owner=? ORDER BY id DESC", (user_id,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]
