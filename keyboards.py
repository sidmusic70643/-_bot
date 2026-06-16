from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as M, ReplyKeyboardMarkup


def login_menu():
    return M([
        [B("👤 Create Account", callback_data="auth:create")],
        [B("🔐 Login",          callback_data="auth:login")],
    ])


def main_menu():
    return ReplyKeyboardMarkup([
        ["🟢 Start Work",    "📂 Select Account"],
        ["✔️ Finish Work",   "🔴 End Work"],
        ["⏳ Pending",       "💱 Rates"],
        ["✏️ Edit Report",   "📊 Report"],
    ], resize_keyboard=True)


def label_kb():
    return M([
        [B("🏷 L1", callback_data="label:L1"), B("🏷 L2", callback_data="label:L2")],
        [B("❌ Cancel", callback_data="cancel")],
    ])


def accounts_kb(accounts: list, prefix: str):
    rows = []
    for a in accounts:
        text = f"🏦 {a['bank_name']} ****{a['last4']} [{a['label']}] — {a['holder_name']}"
        rows.append([B(text, callback_data=f"{prefix}:{a['id']}")])
    rows.append([B("❌ Cancel", callback_data="cancel")])
    return M(rows)


def dashboard_kb(aid: int, eid: int, edit_mode: bool = False):
    p = "editf" if edit_mode else "field"
    rows = [
        [B("💰 INR Credited",       callback_data=f"{p}:{aid}:{eid}:i_inr_credited"),
         B("🔁 Fund Transfer",      callback_data=f"{p}:{aid}:{eid}:l_fund_transferred")],
        [B("💵 Cash Withdrawn",     callback_data=f"{p}:{aid}:{eid}:m_cash_withdrawn"),
         B("💱 Cash Converted",     callback_data=f"{p}:{aid}:{eid}:o_cash_converted")],
        [B("💸 INR Expenses",       callback_data=f"{p}:{aid}:{eid}:q_inr_expenses"),
         B("✅ Total USDT Settled", callback_data=f"{p}:{aid}:{eid}:s_usdt_settled")],
        [B("📉 Losses (USDT)",      callback_data=f"{p}:{aid}:{eid}:aa_losses")],
    ]
    if edit_mode:
        rows += [
            [B("📅 Edit Date",         callback_data=f"editdate:{aid}:{eid}"),
             B("🏦 Edit Bank Name",    callback_data=f"editmeta:{aid}:bank_name")],
            [B("👤 Edit Holder",       callback_data=f"editmeta:{aid}:holder_name"),
             B("🔢 Edit Last 4",       callback_data=f"editmeta:{aid}:last4")],
            [B("🏷 Edit Label",        callback_data=f"editmeta:{aid}:label"),
             B("📅 Edit Start Date",   callback_data=f"editmeta:{aid}:start_date")],
            [B("⏳ INR Pending",       callback_data=f"editf:{aid}:{eid}:k_inr_pending"),
             B("⏳ USDT Pending",      callback_data=f"editf:{aid}:{eid}:u_usdt_pending")],
            [B("📉 Edit Losses",       callback_data=f"editf:{aid}:{eid}:aa_losses")],
            [B("💾 Save & Close",      callback_data=f"editsave:{aid}:{eid}"),
             B("❌ Cancel Edit",       callback_data=f"editcancel:{aid}:{eid}")],
        ]
    else:
        rows += [
            [B("✏️ Edit Fields",  callback_data=f"editmode:{aid}:{eid}"),
             B("🔄 Refresh",      callback_data=f"refresh:{aid}:{eid}")],
            [B("🏠 Main Menu",    callback_data="mainmenu")],
        ]
    return M(rows)


def pending_kb(aid: int, eid: int):
    return M([
        [B("✏️ Edit INR Pending",   callback_data=f"pend_edit:{aid}:{eid}:inr"),
         B("✏️ Edit USDT Pending",  callback_data=f"pend_edit:{aid}:{eid}:usdt")],
        [B("🔓 Clear INR Pending",  callback_data=f"pend_clear:{aid}:{eid}:inr"),
         B("🔓 Clear USDT Pending", callback_data=f"pend_clear:{aid}:{eid}:usdt")],
        [B("« Back", callback_data="pending_back")],
    ])


def rates_kb():
    return M([
        [B("📈 Edit Cash to USDT Conversion Rate", callback_data="rate:conversion_rate")],
        [B("🏦 Edit USDT Settlement Rate",         callback_data="rate:settlement_rate")],
        [B("❌ Cancel", callback_data="cancel")],
    ])


def report_kb():
    return M([
        [B("📅 Search by Date",           callback_data="rpt:date")],
        [B("🔢 Search by Last 4 Digits",  callback_data="rpt:last4")],
        [B("❌ Cancel",                   callback_data="cancel")],
    ])


def edit_report_kb():
    return M([
        [B("📂 Active Account",   callback_data="editrpt:active")],
        [B("📅 Date-wise Search", callback_data="editrpt:date")],
        [B("❌ Cancel",           callback_data="cancel")],
    ])


def edit_entry_choice_kb(aid: int, eid_full: int, eid_date: int = None):
    rows = [[B("📋 Full Account Report", callback_data=f"editopen:{aid}:{eid_full}")]]
    if eid_date:
        rows.append([B("📅 This Date Entry", callback_data=f"editopen:{aid}:{eid_date}")])
    rows.append([B("❌ Cancel", callback_data="cancel")])
    return M(rows)


def confirm_end_kb(aid: int):
    return M([
        [B("✅ Yes, End Work", callback_data=f"confirmend:{aid}"),
         B("❌ Cancel",        callback_data="cancel")],
    ])


def confirm_finish_kb():
    return M([
        [B("✅ Yes, Finish Work", callback_data="confirmfinish"),
         B("❌ Cancel",           callback_data="cancel")],
    ])


def skip_kb(aid: int, eid: int):
    return M([
        [B("⏭ Skip", callback_data=f"refresh:{aid}:{eid}")],
        [B("❌ Cancel", callback_data="cancel")],
    ])


# ── Admin keyboards ────────────────────────────────────────────────────────────

def admin_menu():
    from telegram import ReplyKeyboardMarkup
    return ReplyKeyboardMarkup([
        ["👥 Manage Users"],
        ["🚨 Emergency Stop", "💣 Failsafe"],
    ], resize_keyboard=True)


def admin_users_kb(users: list):
    rows = []
    for u in users:
        rows.append([B(f"👤 {u['user_id']}", callback_data=f"admin_user:{u['user_id']}")])
    rows.append([B("❌ Cancel", callback_data="cancel")])
    return M(rows)


def admin_user_actions_kb(user_id: str):
    return M([
        [B("📂 Active Accounts",   callback_data=f"au_accounts:{user_id}")],
        [B("📊 User Reports",      callback_data=f"au_reports:{user_id}")],
        [B("🗑 Delete User",       callback_data=f"au_delete:{user_id}")],
        [B("« Back",              callback_data="admin_back")],
    ])


def admin_accounts_kb(accounts: list, user_id: str):
    rows = []
    for a in accounts:
        text = f"🏦 {a['bank_name']} ****{a['last4']} [{a['label']}]"
        rows.append([B(text, callback_data=f"admin_selacc:{a['id']}:{user_id}")])
    rows.append([B("« Back", callback_data=f"admin_user:{user_id}")])
    return M(rows)


def admin_report_kb(user_id: str):
    return M([
        [B("📅 Search by Date",         callback_data=f"au_rpt_date:{user_id}")],
        [B("🔢 Search by Last 4 Digits", callback_data=f"au_rpt_last4:{user_id}")],
        [B("« Back",                    callback_data=f"admin_user:{user_id}")],
    ])


def confirm_delete_user_kb(user_id: str):
    return M([
        [B(f"✅ Yes, delete {user_id}", callback_data=f"au_confirm_delete:{user_id}"),
         B("❌ Cancel",                callback_data=f"admin_user:{user_id}")],
    ])


def confirm_failsafe_kb():
    return M([
        [B("💣 YES, WIPE EVERYTHING", callback_data="admin_failsafe_confirm"),
         B("❌ Cancel",               callback_data="cancel")],
    ])


def confirm_estop_kb():
    return M([
        [B("🚨 YES, STOP BOT", callback_data="admin_estop_confirm"),
         B("❌ Cancel",         callback_data="cancel")],
    ])
