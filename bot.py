"""Accounting Telegram Bot — Full Build with Login + Google Sheets Sync"""
import logging, os
from datetime import datetime

# ── Load .env file if present (so BOT_TOKEN, SPREADSHEET_ID, etc. are available) ──
def _load_dotenv():
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = value

_load_dotenv()

from telegram import Update, ReplyKeyboardRemove
from telegram.request import HTTPXRequest
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ConversationHandler, ContextTypes, filters,
)
import database as db
import keyboards as kb
import formatters as fmt
import sheets

logging.basicConfig(format="%(asctime)s [%(levelname)s] %(name)s: %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)
TOKEN = os.getenv("BOT_TOKEN", "YOUR_BOT_TOKEN_HERE")

# ── States ─────────────────────────────────────────────────────────────────────
(
    AUTH_CHOICE,                          # Login menu
    CREATE_USERID, CREATE_PASS,           # Create account
    LOGIN_USERID, LOGIN_PASS,             # Login
    SW_BANK, SW_HOLDER, SW_LAST4, SW_LABEL,  # Start Work
    FIELD_INPUT,                          # Enter value for a field
    EDITF_INPUT,                          # Edit field (edit mode)
    EDITDATE_INPUT,                       # Edit entry date
    EDITMETA_INPUT,                       # Edit account meta
    RATE_INPUT,                           # Enter rate
    PEND_EDIT_INPUT,                      # Edit pending
    RPT_INPUT,                            # Report search
    EDITRPT_DATE,                         # Edit report date
    ADMIN_RPT_INPUT,                      # Admin report search input
) = range(18)

ADMIN_MENU_FILTER = filters.Regex(r"^(👥 Manage Users|🚨 Emergency Stop|💣 Failsafe)$")

FIELD_LABELS = {
    "i_inr_credited":     "💰 INR Credited",
    "l_fund_transferred": "🔁 Fund Transferred",
    "m_cash_withdrawn":   "💵 Cash Withdrawn",
    "o_cash_converted":   "💱 Cash Converted",
    "q_inr_expenses":     "💸 INR Expenses",
    "s_usdt_settled":     "✅ Total USDT Settled",
    "aa_losses":          "📉 Losses (USDT)",
    "k_inr_pending":      "⏳ INR Withdrawal Pending",
    "u_usdt_pending":     "⏳ USDT Settlement Pending",
}
META_LABELS = {
    "bank_name":   "🏦 Bank Name",
    "holder_name": "👤 Account Holder",
    "last4":       "🔢 Last 4 Digits",
    "label":       "🏷 Label (L1/L2)",
    "start_date":  "📅 Start Date (YYYY-MM-DD)",
}
OPTIONAL_FIELDS = {"l_fund_transferred", "q_inr_expenses"}
MENU_FILTER = filters.Regex(
    r"^(🟢 Start Work|📂 Select Account|✔️ Finish Work|🔴 End Work"
    r"|⏳ Pending|💱 Rates|✏️ Edit Report|📊 Report)$"
)


# ── Auth guard ─────────────────────────────────────────────────────────────────

def get_owner(context: ContextTypes.DEFAULT_TYPE) -> str | None:
    return context.user_data.get("owner")


async def require_login(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Returns True if user is logged in, else shows login menu."""
    if get_owner(context):
        return True
    # Try restore from persistent session
    tg_id = update.effective_user.id if update.effective_user else None
    if tg_id:
        owner = db.get_session(tg_id)
        if owner:
            context.user_data["owner"] = owner
            return True
    msg = update.message or (update.callback_query.message if update.callback_query else None)
    if msg:
        await msg.reply_text(
            "🔐 *Please login first.* Send /start",
            parse_mode="Markdown",
        )
    return False


# ── Helpers ────────────────────────────────────────────────────────────────────

async def _del(context, chat_id, msg_id):
    try:
        await context.bot.delete_message(chat_id, msg_id)
    except Exception:
        pass


async def _send_dashboard(update: Update, context: ContextTypes.DEFAULT_TYPE,
                           aid: int, eid: int, edit_mode=False, edit_msg=False):
    owner  = get_owner(context)
    acc    = db.get_account(aid)
    entry  = db.get_entry(eid)
    rates  = db.get_rates(owner)
    text   = fmt.entry_dashboard(acc, entry, rates)
    markup = kb.dashboard_kb(aid, eid, edit_mode=edit_mode)
    if edit_msg and update.callback_query:
        try:
            await update.callback_query.edit_message_text(text, parse_mode="Markdown", reply_markup=markup)
            return
        except Exception:
            pass
    msg = update.message if update.message else update.callback_query.message
    await msg.reply_text(text, parse_mode="Markdown", reply_markup=markup)


def _calc_prompt(label: str, current: float, optional=False) -> str:
    return (
        f"✏️ *{label}*\nCurrent: `{current:,.4f}`\n\n"
        f"Enter value or expression:\n"
        f"  `5000`  → set to 5000\n  `+1000` → add\n"
        f"  `-500`  → subtract\n  `*1.05` → multiply\n  `/83.5` → divide"
        + ("\n\n_(optional — tap Skip)_" if optional else "")
    )


async def _sheets_sync(context: ContextTypes.DEFAULT_TYPE):
    """Background sync to Google Sheets."""
    owner = get_owner(context)
    if not owner:
        return
    if not sheets.is_configured():
        logger.debug("[Sheets] Sync skipped — not configured")
        return
    try:
        entries = db.get_all_entries_for_sheet(owner)
        rates   = db.get_rates(owner)
        ok = sheets.sync_user(owner, entries, rates)
        if ok:
            logger.info(f"[Sheets] ✅ Synced {len(entries)} entries for user '{owner}'")
        else:
            logger.warning(f"[Sheets] ❌ Sync returned False for user '{owner}'")
    except Exception as e:
        logger.warning(f"[Sheets] ❌ Sync exception for '{owner}': {e}")


# ══════════════════════════════════════════════════════════════════════════════
# /start — show login menu
# ══════════════════════════════════════════════════════════════════════════════

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    """Log all errors."""
    logger.error(f"Exception while handling update: {context.error}", exc_info=context.error)
    # Try to notify user
    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text(
                "⚠️ An error occurred. Please try again or send /start"
            )
        except Exception:
            pass


async def cmd_sheetstatus(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Check Google Sheets connection status."""
    await update.message.reply_text("🔄 Testing Google Sheets connection...")
    ok, msg = sheets.test_connection()
    if ok:
        await update.message.reply_text(f"✅ *Google Sheets OK*\n\n{msg}", parse_mode="Markdown")
    else:
        await update.message.reply_text(
            f"❌ *Google Sheets Error*\n\n`{msg}`\n\n"
            f"Check the `SHEETS_SETUP.md` file for setup instructions.",
            parse_mode="Markdown",
        )


async def cmd_purge(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Delete recent messages and stay logged in."""
    chat_id = update.effective_chat.id
    msg_id  = update.message.message_id

    # Delete the /purge command message itself first
    try:
        await context.bot.delete_message(chat_id=chat_id, message_id=msg_id)
    except Exception:
        pass

    # Delete up to 200 previous messages
    for i in range(msg_id - 1, max(msg_id - 201, 0), -1):
        try:
            await context.bot.delete_message(chat_id=chat_id, message_id=i)
        except Exception:
            pass

    # Restore session if needed
    owner = get_owner(context)
    if not owner:
        owner = db.get_session(update.effective_user.id)
        if owner:
            context.user_data["owner"] = owner

    if owner:
        is_admin_user = db.is_admin(owner)
        await context.bot.send_message(
            chat_id=chat_id,
            text=f"🧹 *Chat cleared.*\nWelcome back, *{owner}*!",
            parse_mode="Markdown",
            reply_markup=kb.admin_menu() if is_admin_user else kb.main_menu(),
        )
    else:
        await context.bot.send_message(
            chat_id=chat_id,
            text="🧹 Chat cleared. Send /start to login.",
        )


async def cmd_logout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Log out user — data is preserved, session is cleared."""
    chat_id = update.effective_chat.id
    msg_id  = update.message.message_id
    tg_id   = update.effective_user.id

    # Delete /logout message
    try:
        await context.bot.delete_message(chat_id=chat_id, message_id=msg_id)
    except Exception:
        pass

    # Delete recent messages
    for i in range(msg_id - 1, max(msg_id - 201, 0), -1):
        try:
            await context.bot.delete_message(chat_id=chat_id, message_id=i)
        except Exception:
            pass

    # Clear session from memory and DB (data is NOT deleted)
    context.user_data.clear()
    db.delete_session(tg_id)

    await context.bot.send_message(
        chat_id=chat_id,
        text=(
            "👋 *Logged out successfully.*\n\n"
            "Your data is safely stored.\n"
            "Send /start to login again."
        ),
        parse_mode="Markdown",
    )


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Restore session from DB if not in memory
    owner = get_owner(context)
    if not owner:
        owner = db.get_session(update.effective_user.id)
        if owner:
            context.user_data["owner"] = owner

    if owner:
        is_admin_user = db.is_admin(owner)
        greeting = "👑 *Greetings Boss!*" if is_admin_user else f"👋 Welcome back, *{owner}*!"
        await update.message.reply_text(
            greeting,
            parse_mode="Markdown",
            reply_markup=kb.admin_menu() if is_admin_user else kb.main_menu(),
        )
        return ConversationHandler.END

    await update.message.reply_text(
        "👋 *Welcome to Accounting Bot!*\n\nPlease login or create an account:",
        parse_mode="Markdown",
        reply_markup=kb.login_menu(),
    )
    return AUTH_CHOICE


# ══════════════════════════════════════════════════════════════════════════════
# AUTH FLOW
# ══════════════════════════════════════════════════════════════════════════════

async def auth_choice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    action = q.data.split(":")[1]
    if action == "create":
        await q.edit_message_text(
            "👤 *Create Account*\n\nEnter a *User ID*:\n"
            "• At least 6 characters\n• Letters and numbers only\n• Must be unique",
            parse_mode="Markdown",
        )
        return CREATE_USERID
    else:
        await q.edit_message_text("🔐 *Login*\n\nEnter your *User ID*:", parse_mode="Markdown")
        return LOGIN_USERID


# ── Create account ─────────────────────────────────────────────────────────────

async def create_userid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    val = update.message.text.strip()
    await update.message.delete()
    if not val.isalnum():
        err = await update.message.reply_text(
            "❗ User ID must be *alphanumeric only* (letters & numbers, no symbols).",
            parse_mode="Markdown"
        )
        context.user_data["_last_err"] = err.message_id
        return CREATE_USERID
    if len(val) < 6:
        err = await update.message.reply_text("❗ User ID must be at least *6 characters*.", parse_mode="Markdown")
        context.user_data["_last_err"] = err.message_id
        return CREATE_USERID
    context.user_data["new_uid"] = val
    await _del(context, update.message.chat_id, context.user_data.pop("_last_err", 0))
    await update.message.reply_text("🔑 Set a *Password* (min 6 characters):", parse_mode="Markdown")
    return CREATE_PASS


async def create_pass(update: Update, context: ContextTypes.DEFAULT_TYPE):
    val = update.message.text.strip()
    await update.message.delete()
    if len(val) < 6:
        err = await update.message.reply_text("❗ Password must be at least *6 characters*.", parse_mode="Markdown")
        context.user_data["_last_err"] = err.message_id
        return CREATE_PASS
    uid = context.user_data.get("new_uid")
    ok, msg = db.create_user(uid, val, update.message.from_user.id)
    if not ok:
        err = await update.message.reply_text(f"❗ {msg}", parse_mode="Markdown")
        if "User ID" in msg:
            # ID already taken — restart
            await update.message.reply_text("Enter a different *User ID*:", parse_mode="Markdown")
            return CREATE_USERID
        context.user_data["_last_err"] = err.message_id
        return CREATE_PASS
    context.user_data["owner"] = uid
    await update.message.reply_text(
        f"✅ *Account created!*\nUser ID: `{uid}`\n\nYou are now logged in.",
        parse_mode="Markdown",
        reply_markup=kb.main_menu(),
    )
    return ConversationHandler.END


# ── Login ──────────────────────────────────────────────────────────────────────

async def login_userid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    val = update.message.text.strip()
    await update.message.delete()
    context.user_data["login_uid"] = val
    await update.message.reply_text("🔑 Enter your *Password*:", parse_mode="Markdown")
    return LOGIN_PASS


async def login_pass(update: Update, context: ContextTypes.DEFAULT_TYPE):
    val = update.message.text.strip()
    await update.message.delete()
    uid = context.user_data.get("login_uid", "")
    ok, msg = db.login_user(uid, val)
    if not ok:
        if msg == "user_not_found":
            await update.message.reply_text(
                "❌ *User does not exist.*\nCheck your User ID or create an account.",
                parse_mode="Markdown", reply_markup=kb.login_menu(),
            )
        else:
            await update.message.reply_text(
                "❌ *Wrong credentials.*\nPassword is incorrect.",
                parse_mode="Markdown", reply_markup=kb.login_menu(),
            )
        return AUTH_CHOICE
    context.user_data["owner"] = uid
    db.update_telegram_id(uid, update.message.from_user.id)
    db.save_session(update.message.from_user.id, uid)

    # Admin login
    if db.is_admin(uid):
        await update.message.reply_text(
            f"👑 *Greetings Boss!*\n\nWelcome to the Admin Panel.",
            parse_mode="Markdown",
            reply_markup=kb.admin_menu(),
        )
        return ConversationHandler.END

    # Normal user login
    await update.message.reply_text(
        f"✅ *Login successful!*\nWelcome, *{uid}*",
        parse_mode="Markdown",
        reply_markup=kb.main_menu(),
    )
    return ConversationHandler.END


# ══════════════════════════════════════════════════════════════════════════════
# MENU ROUTER
# ══════════════════════════════════════════════════════════════════════════════

async def menu_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_login(update, context):
        return AUTH_CHOICE
    owner = get_owner(context)
    text  = update.message.text.strip()

    if text == "🟢 Start Work":
        await update.message.reply_text(
            "🏦 *New Account — Step 1/4*\n\nEnter *Bank Name*:",
            parse_mode="Markdown", reply_markup=ReplyKeyboardRemove(),
        )
        return SW_BANK

    elif text == "📂 Select Account":
        accounts = db.get_active_accounts(owner)
        if not accounts:
            await update.message.reply_text("No active accounts. Use *🟢 Start Work* first.",
                                             parse_mode="Markdown", reply_markup=kb.main_menu())
            return ConversationHandler.END
        await update.message.reply_text("📂 *Select Active Account:*", parse_mode="Markdown",
                                         reply_markup=kb.accounts_kb(accounts, "selacc"))
        return ConversationHandler.END

    elif text == "✔️ Finish Work":
        accounts = db.get_active_accounts(owner)
        if not accounts:
            await update.message.reply_text("No active accounts.", reply_markup=kb.main_menu())
            return ConversationHandler.END
        names = "\n".join(f"  🏦 {a['bank_name']} ****{a['last4']} [{a['label']}]" for a in accounts)
        await update.message.reply_text(
            f"✔️ *Finish Work*\n\nSaves today's values for all active accounts.\n"
            f"Daily fields reset to 0. Pending fields kept.\n\n*Accounts:*\n{names}",
            parse_mode="Markdown", reply_markup=kb.confirm_finish_kb(),
        )
        return ConversationHandler.END

    elif text == "🔴 End Work":
        accounts = db.get_active_accounts(owner)
        if not accounts:
            await update.message.reply_text("No active accounts to close.", reply_markup=kb.main_menu())
            return ConversationHandler.END
        await update.message.reply_text("🔴 *End Work — Select account to close:*",
                                         parse_mode="Markdown",
                                         reply_markup=kb.accounts_kb(accounts, "endwork"))
        return ConversationHandler.END

    elif text == "⏳ Pending":
        accounts = db.get_active_accounts(owner)
        if not accounts:
            await update.message.reply_text("No active accounts.", reply_markup=kb.main_menu())
            return ConversationHandler.END
        await update.message.reply_text("⏳ *Pending — Select Account:*", parse_mode="Markdown",
                                         reply_markup=kb.accounts_kb(accounts, "pending"))
        return ConversationHandler.END

    elif text == "💱 Rates":
        rates = db.get_rates(owner)
        await update.message.reply_text(fmt.rates_display(rates), parse_mode="Markdown",
                                         reply_markup=kb.rates_kb())
        return ConversationHandler.END

    elif text == "✏️ Edit Report":
        await update.message.reply_text("✏️ *Edit Report — Choose:*", parse_mode="Markdown",
                                         reply_markup=kb.edit_report_kb())
        return ConversationHandler.END

    elif text == "📊 Report":
        await update.message.reply_text("📊 *Report — Choose search type:*", parse_mode="Markdown",
                                         reply_markup=kb.report_kb())
        return ConversationHandler.END

    return ConversationHandler.END


# ══════════════════════════════════════════════════════════════════════════════
# START WORK
# ══════════════════════════════════════════════════════════════════════════════

async def sw_bank(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["sw"] = {"bank": update.message.text.strip()}
    await update.message.delete()
    await update.message.reply_text("Step 2/4 — *Account Holder Name*:", parse_mode="Markdown")
    return SW_HOLDER

async def sw_holder(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["sw"]["holder"] = update.message.text.strip()
    await update.message.delete()
    await update.message.reply_text("Step 3/4 — *Last 4 Digits* of account:", parse_mode="Markdown")
    return SW_LAST4

async def sw_last4(update: Update, context: ContextTypes.DEFAULT_TYPE):
    val = update.message.text.strip()
    await update.message.delete()
    if not val.isdigit() or len(val) != 4:
        await update.message.reply_text("❗ Must be exactly *4 digits*:", parse_mode="Markdown")
        return SW_LAST4
    context.user_data["sw"]["last4"] = val
    await update.message.reply_text("Step 4/4 — Select *Label*:", parse_mode="Markdown",
                                     reply_markup=kb.label_kb())
    return SW_LABEL

async def sw_label(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.data == "cancel":
        await q.edit_message_text("❌ Cancelled.")
        await q.message.reply_text("Main Menu:", reply_markup=kb.main_menu())
        return ConversationHandler.END
    label = q.data.split(":")[1]
    sw    = context.user_data.get("sw", {})
    owner = get_owner(context)
    aid   = db.create_account(owner, sw["bank"], sw["holder"], sw["last4"], label)
    entry = db.get_or_create_today_entry(aid, owner)
    await q.edit_message_text(
        f"✅ *Account created!*\n🏦 {sw['bank']} | 👤 {sw['holder']} | ****{sw['last4']} | 🏷 {label}",
        parse_mode="Markdown",
    )
    await q.message.reply_text("Opening dashboard...", reply_markup=kb.main_menu())
    await _send_dashboard(update, context, aid, entry["id"])
    await _sheets_sync(context)
    return ConversationHandler.END


# ══════════════════════════════════════════════════════════════════════════════
# SELECT ACCOUNT
# ══════════════════════════════════════════════════════════════════════════════

async def cb_selacc(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_login(update, context): return
    q     = update.callback_query
    await q.answer()
    owner = get_owner(context)
    aid   = int(q.data.split(":")[1])
    entry = db.get_or_create_today_entry(aid, owner)
    try: await q.delete_message()
    except: pass
    await _send_dashboard(update, context, aid, entry["id"])


# ══════════════════════════════════════════════════════════════════════════════
# FIELD INPUT — normal dashboard
# ══════════════════════════════════════════════════════════════════════════════

async def cb_field(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_login(update, context): return
    q = update.callback_query
    await q.answer()
    _, aid, eid, field = q.data.split(":", 3)
    context.user_data.update({
        "f_aid": int(aid), "f_eid": int(eid), "f_field": field,
        "f_dash_id": q.message.message_id, "f_chat_id": q.message.chat_id,
    })
    entry    = db.get_entry(int(eid))
    cur      = entry.get(field, 0) or 0
    label    = FIELD_LABELS.get(field, field)
    optional = field in OPTIONAL_FIELDS
    prompt   = await q.message.reply_text(
        _calc_prompt(label, cur, optional), parse_mode="Markdown",
        reply_markup=kb.skip_kb(int(aid), int(eid)) if optional else None,
    )
    context.user_data["f_prompt_id"] = prompt.message_id
    return FIELD_INPUT


async def field_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    owner = get_owner(context)
    aid   = context.user_data["f_aid"]
    eid   = context.user_data["f_eid"]
    field = context.user_data["f_field"]
    chat  = update.message.chat_id

    entry = db.get_entry(eid)
    cur   = entry.get(field, 0) or 0
    val   = db.apply_calc(cur, update.message.text.strip())

    # Always delete user message and prompt
    await _del(context, chat, update.message.message_id)
    await _del(context, chat, context.user_data.get("f_prompt_id"))

    if val is None:
        prompt = await update.message.reply_text(
            "❗ Invalid. Use a number or `+x` `-x` `*x` `/x`.", parse_mode="Markdown"
        )
        context.user_data["f_prompt_id"] = prompt.message_id
        return FIELD_INPUT

    db.update_entry_field(eid, field, val, owner)

    # Refresh dashboard in-place
    acc    = db.get_account(aid)
    entry  = db.get_entry(eid)
    rates  = db.get_rates(owner)
    text   = fmt.entry_dashboard(acc, entry, rates)
    markup = kb.dashboard_kb(aid, eid)
    try:
        await context.bot.edit_message_text(
            chat_id=chat, message_id=context.user_data.get("f_dash_id"),
            text=text, parse_mode="Markdown", reply_markup=markup,
        )
    except Exception:
        await update.message.reply_text(text, parse_mode="Markdown", reply_markup=markup)

    await _sheets_sync(context)
    return ConversationHandler.END


# ══════════════════════════════════════════════════════════════════════════════
# EDIT MODE
# ══════════════════════════════════════════════════════════════════════════════

async def cb_editmode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_login(update, context): return
    q = update.callback_query
    await q.answer()
    _, aid, eid = q.data.split(":")
    await _send_dashboard(update, context, int(aid), int(eid), edit_mode=True, edit_msg=True)


async def cb_editf(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_login(update, context): return
    q = update.callback_query
    await q.answer()
    _, aid, eid, field = q.data.split(":", 3)
    context.user_data.update({
        "f_aid": int(aid), "f_eid": int(eid), "f_field": field,
        "f_dash_id": q.message.message_id, "f_chat_id": q.message.chat_id,
        "f_edit_mode": True,
    })
    entry = db.get_entry(int(eid))
    cur   = entry.get(field, 0) or 0
    label = FIELD_LABELS.get(field, field)
    prompt = await q.message.reply_text(_calc_prompt(label, cur), parse_mode="Markdown")
    context.user_data["f_prompt_id"] = prompt.message_id
    return EDITF_INPUT


async def editf_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    owner = get_owner(context)
    aid   = context.user_data["f_aid"]
    eid   = context.user_data["f_eid"]
    field = context.user_data["f_field"]
    chat  = update.message.chat_id

    entry = db.get_entry(eid)
    cur   = entry.get(field, 0) or 0
    val   = db.apply_calc(cur, update.message.text.strip())

    await _del(context, chat, update.message.message_id)
    await _del(context, chat, context.user_data.get("f_prompt_id"))

    if val is None:
        prompt = await update.message.reply_text("❗ Invalid. Try again:", parse_mode="Markdown")
        context.user_data["f_prompt_id"] = prompt.message_id
        return EDITF_INPUT

    db.update_entry_field(eid, field, val, owner)

    acc    = db.get_account(aid)
    entry  = db.get_entry(eid)
    rates  = db.get_rates(owner)
    text   = fmt.entry_dashboard(acc, entry, rates)
    markup = kb.dashboard_kb(aid, eid, edit_mode=True)
    try:
        await context.bot.edit_message_text(
            chat_id=chat, message_id=context.user_data.get("f_dash_id"),
            text=text, parse_mode="Markdown", reply_markup=markup,
        )
    except Exception:
        await update.message.reply_text(text, parse_mode="Markdown", reply_markup=markup)

    await _sheets_sync(context)
    return ConversationHandler.END


async def cb_editsave(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer("✅ Saved!")
    _, aid, eid = q.data.split(":")
    await _send_dashboard(update, context, int(aid), int(eid), edit_mode=False, edit_msg=True)


async def cb_editcancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer("Cancelled")
    _, aid, eid = q.data.split(":")
    await _send_dashboard(update, context, int(aid), int(eid), edit_mode=False, edit_msg=True)


# ── Edit date ──────────────────────────────────────────────────────────────────

async def cb_editdate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_login(update, context): return
    q = update.callback_query
    await q.answer()
    _, aid, eid = q.data.split(":")
    context.user_data.update({"ed_aid": int(aid), "ed_eid": int(eid),
                               "ed_dash_id": q.message.message_id, "ed_chat": q.message.chat_id})
    entry = db.get_entry(int(eid))
    prompt = await q.message.reply_text(
        f"📅 *Edit Entry Date*\nCurrent: `{entry['entry_date']}`\n\nEnter (`YYYY-MM-DD`):",
        parse_mode="Markdown",
    )
    context.user_data["ed_prompt_id"] = prompt.message_id
    return EDITDATE_INPUT


async def editdate_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    owner = get_owner(context)
    aid   = context.user_data["ed_aid"]
    eid   = context.user_data["ed_eid"]
    chat  = update.message.chat_id
    val   = update.message.text.strip()

    await _del(context, chat, update.message.message_id)
    await _del(context, chat, context.user_data.get("ed_prompt_id"))

    try:
        datetime.strptime(val, "%Y-%m-%d")
    except ValueError:
        prompt = await update.message.reply_text("❗ Use `YYYY-MM-DD`.", parse_mode="Markdown")
        context.user_data["ed_prompt_id"] = prompt.message_id
        return EDITDATE_INPUT

    db.update_entry_date(eid, val)
    acc    = db.get_account(aid)
    entry  = db.get_entry(eid)
    rates  = db.get_rates(owner)
    text   = fmt.entry_dashboard(acc, entry, rates)
    markup = kb.dashboard_kb(aid, eid, edit_mode=True)
    try:
        await context.bot.edit_message_text(
            chat_id=chat, message_id=context.user_data.get("ed_dash_id"),
            text=text, parse_mode="Markdown", reply_markup=markup,
        )
    except Exception:
        await update.message.reply_text(text, parse_mode="Markdown", reply_markup=markup)

    await _sheets_sync(context)
    return ConversationHandler.END


# ── Edit account meta ──────────────────────────────────────────────────────────

async def cb_editmeta(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_login(update, context): return
    q = update.callback_query
    await q.answer()
    _, aid, field = q.data.split(":")
    context.user_data.update({"em_aid": int(aid), "em_field": field,
                               "em_dash_id": q.message.message_id, "em_chat": q.message.chat_id})
    acc   = db.get_account(int(aid))
    cur   = acc.get(field, "") or ""
    label = META_LABELS.get(field, field)
    hint  = "\n\nEnter `L1` or `L2`:" if field == "label" else f"\nCurrent: `{cur}`\n\nEnter new value:"
    prompt = await q.message.reply_text(f"✏️ *{label}*{hint}", parse_mode="Markdown")
    context.user_data["em_prompt_id"] = prompt.message_id
    return EDITMETA_INPUT


async def editmeta_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    owner = get_owner(context)
    aid   = context.user_data["em_aid"]
    field = context.user_data["em_field"]
    chat  = update.message.chat_id
    val   = update.message.text.strip()

    await _del(context, chat, update.message.message_id)
    await _del(context, chat, context.user_data.get("em_prompt_id"))

    if field == "label" and val.upper() not in ("L1", "L2"):
        p = await update.message.reply_text("❗ Enter `L1` or `L2`.", parse_mode="Markdown")
        context.user_data["em_prompt_id"] = p.message_id
        return EDITMETA_INPUT
    if field == "last4" and (not val.isdigit() or len(val) != 4):
        p = await update.message.reply_text("❗ Must be 4 digits.", parse_mode="Markdown")
        context.user_data["em_prompt_id"] = p.message_id
        return EDITMETA_INPUT
    if field == "start_date":
        try: datetime.strptime(val, "%Y-%m-%d")
        except ValueError:
            p = await update.message.reply_text("❗ Use `YYYY-MM-DD`.", parse_mode="Markdown")
            context.user_data["em_prompt_id"] = p.message_id
            return EDITMETA_INPUT

    db.update_account_meta(aid, field, val.upper() if field == "label" else val)
    entry  = db.get_or_create_today_entry(aid, owner)
    acc    = db.get_account(aid)
    rates  = db.get_rates(owner)
    text   = fmt.entry_dashboard(acc, entry, rates)
    markup = kb.dashboard_kb(aid, entry["id"], edit_mode=True)
    try:
        await context.bot.edit_message_text(
            chat_id=chat, message_id=context.user_data.get("em_dash_id"),
            text=text, parse_mode="Markdown", reply_markup=markup,
        )
    except Exception:
        await update.message.reply_text(text, parse_mode="Markdown", reply_markup=markup)

    await _sheets_sync(context)
    return ConversationHandler.END


# ══════════════════════════════════════════════════════════════════════════════
# PENDING
# ══════════════════════════════════════════════════════════════════════════════

async def cb_pending(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_login(update, context): return
    q     = update.callback_query
    await q.answer()
    owner = get_owner(context)
    aid   = int(q.data.split(":")[1])
    entry = db.get_or_create_today_entry(aid, owner)
    acc   = db.get_account(aid)
    await q.edit_message_text(fmt.pending_dashboard(acc, entry), parse_mode="Markdown",
                               reply_markup=kb.pending_kb(aid, entry["id"]))


async def cb_pend_edit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_login(update, context): return
    q = update.callback_query
    await q.answer()
    _, aid, eid, ptype = q.data.split(":")
    field = "k_inr_pending" if ptype == "inr" else "u_usdt_pending"
    entry = db.get_entry(int(eid))
    cur   = entry.get(field, 0) or 0
    context.user_data.update({"f_aid": int(aid), "f_eid": int(eid), "f_field": field,
                               "f_dash_id": q.message.message_id, "f_chat_id": q.message.chat_id,
                               "f_pending": True})
    prompt = await q.message.reply_text(_calc_prompt(FIELD_LABELS[field], cur), parse_mode="Markdown")
    context.user_data["f_prompt_id"] = prompt.message_id
    return PEND_EDIT_INPUT


async def pend_edit_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    owner = get_owner(context)
    aid   = context.user_data["f_aid"]
    eid   = context.user_data["f_eid"]
    field = context.user_data["f_field"]
    chat  = update.message.chat_id

    entry = db.get_entry(eid)
    cur   = entry.get(field, 0) or 0
    val   = db.apply_calc(cur, update.message.text.strip())

    await _del(context, chat, update.message.message_id)
    await _del(context, chat, context.user_data.get("f_prompt_id"))

    if val is None:
        p = await update.message.reply_text("❗ Invalid. Try again:", parse_mode="Markdown")
        context.user_data["f_prompt_id"] = p.message_id
        return PEND_EDIT_INPUT

    db.update_entry_field(eid, field, val, owner)
    acc   = db.get_account(aid)
    entry = db.get_entry(eid)
    try:
        await context.bot.edit_message_text(
            chat_id=chat, message_id=context.user_data.get("f_dash_id"),
            text=fmt.pending_dashboard(acc, entry), parse_mode="Markdown",
            reply_markup=kb.pending_kb(aid, eid),
        )
    except Exception:
        await update.message.reply_text(fmt.pending_dashboard(acc, entry), parse_mode="Markdown",
                                         reply_markup=kb.pending_kb(aid, eid))
    await _sheets_sync(context)
    return ConversationHandler.END


async def cb_pend_clear(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_login(update, context): return
    q = update.callback_query
    _, aid, eid, ptype = q.data.split(":")
    owner = get_owner(context)
    db.clear_pending(int(eid), ptype, owner)
    label = "INR Withdrawal Pending" if ptype == "inr" else "USDT Settlement Pending"
    await q.answer(f"✅ {label} cleared!", show_alert=True)
    acc   = db.get_account(int(aid))
    entry = db.get_entry(int(eid))
    await q.edit_message_text(fmt.pending_dashboard(acc, entry), parse_mode="Markdown",
                               reply_markup=kb.pending_kb(int(aid), int(eid)))
    await _sheets_sync(context)


async def cb_pending_back(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_login(update, context): return
    q     = update.callback_query
    await q.answer()
    owner = get_owner(context)
    await q.edit_message_text("⏳ Select account:", parse_mode="Markdown",
                               reply_markup=kb.accounts_kb(db.get_active_accounts(owner), "pending"))


# ══════════════════════════════════════════════════════════════════════════════
# RATES
# ══════════════════════════════════════════════════════════════════════════════

async def cb_rate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_login(update, context): return
    q = update.callback_query
    await q.answer()
    owner = get_owner(context)
    field = q.data.split(":")[1]
    rates = db.get_rates(owner)
    cur   = rates.get(field, 0) or 0
    label = "📈 Cash to USDT Conversion Rate" if field == "conversion_rate" else "🏦 USDT Settlement Rate"
    context.user_data.update({"rate_field": field, "rate_dash_id": q.message.message_id,
                               "rate_chat": q.message.chat_id})
    prompt = await q.message.reply_text(_calc_prompt(label, cur), parse_mode="Markdown")
    context.user_data["rate_prompt_id"] = prompt.message_id
    return RATE_INPUT


async def rate_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    owner = get_owner(context)
    field = context.user_data["rate_field"]
    chat  = update.message.chat_id
    rates = db.get_rates(owner)
    cur   = rates.get(field, 0) or 0
    val   = db.apply_calc(cur, update.message.text.strip())

    await _del(context, chat, update.message.message_id)
    await _del(context, chat, context.user_data.get("rate_prompt_id"))

    if val is None or val <= 0:
        p = await update.message.reply_text("❗ Enter a valid positive rate.", parse_mode="Markdown")
        context.user_data["rate_prompt_id"] = p.message_id
        return RATE_INPUT

    db.set_rate(owner, field, val)
    rates = db.get_rates(owner)
    try:
        await context.bot.edit_message_text(
            chat_id=chat, message_id=context.user_data.get("rate_dash_id"),
            text=fmt.rates_display(rates), parse_mode="Markdown", reply_markup=kb.rates_kb(),
        )
    except Exception:
        await update.message.reply_text(fmt.rates_display(rates), parse_mode="Markdown",
                                         reply_markup=kb.rates_kb())
    await _sheets_sync(context)
    return ConversationHandler.END


# ══════════════════════════════════════════════════════════════════════════════
# FINISH WORK
# ══════════════════════════════════════════════════════════════════════════════

async def cb_confirmfinish(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_login(update, context): return
    q     = update.callback_query
    await q.answer()
    owner = get_owner(context)
    accounts = db.get_active_accounts(owner)
    results  = []
    for acc in accounts:
        entry = db.finish_work(acc["id"], owner)
        tag   = "🏖 Holiday" if entry.get("is_holiday") else "✅ Saved"
        results.append(f"  {tag} — {acc['bank_name']} ****{acc['last4']}")
    await q.edit_message_text(
        "✔️ *Finish Work Complete*\n\n" + "\n".join(results) +
        "\n\n_Daily fields reset. Pending fields kept._",
        parse_mode="Markdown",
    )
    await q.message.reply_text("Main Menu:", reply_markup=kb.main_menu())
    await _sheets_sync(context)


# ══════════════════════════════════════════════════════════════════════════════
# END WORK
# ══════════════════════════════════════════════════════════════════════════════

async def cb_endwork(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_login(update, context): return
    q   = update.callback_query
    await q.answer()
    aid = int(q.data.split(":")[1])
    acc = db.get_account(aid)
    tot = db.get_account_totals(aid)
    await q.edit_message_text(
        f"🔴 *Close Account?*\n\n🏦 {acc['bank_name']} ****{acc['last4']} [{acc['label']}]\n"
        f"👤 {acc['holder_name']}\n🗓 Days: {acc['days_active']} | Entries: {tot.get('entry_count',0)}\n\n"
        f"This permanently closes the account and generates final PNL.",
        parse_mode="Markdown", reply_markup=kb.confirm_end_kb(aid),
    )


async def cb_confirmend(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_login(update, context): return
    q   = update.callback_query
    await q.answer()
    aid = int(q.data.split(":")[1])
    db.close_account(aid)
    acc     = db.get_account(aid)
    totals  = db.get_account_totals(aid)
    entries = db.get_entries_for_account(aid)
    await q.edit_message_text(fmt.account_summary(acc, totals, entries), parse_mode="Markdown")
    await q.message.reply_text("✅ Account closed.", reply_markup=kb.main_menu())
    await _sheets_sync(context)


# ══════════════════════════════════════════════════════════════════════════════
# REPORT
# ══════════════════════════════════════════════════════════════════════════════

async def cb_report(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_login(update, context): return
    q = update.callback_query
    await q.answer()
    rtype = q.data.split(":")[1]
    context.user_data["rpt_type"] = rtype
    if rtype == "date":
        await q.edit_message_text("📅 Enter date (`YYYY-MM-DD`):", parse_mode="Markdown")
    else:
        await q.edit_message_text("🔢 Enter *last 4 digits*:", parse_mode="Markdown")
    return RPT_INPUT


async def rpt_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    owner = get_owner(context)
    val   = update.message.text.strip()
    rtype = context.user_data.get("rpt_type")
    await _del(context, update.message.chat_id, update.message.message_id)
    if rtype == "date":
        try: datetime.strptime(val, "%Y-%m-%d")
        except ValueError:
            await update.message.reply_text("❗ Use `YYYY-MM-DD`.", parse_mode="Markdown")
            return RPT_INPUT
        entries = db.search_by_date(owner, val)
        await update.message.reply_text(fmt.report_date(entries, val), parse_mode="Markdown",
                                         reply_markup=kb.main_menu())
    else:
        if not val.isdigit() or len(val) != 4:
            await update.message.reply_text("❗ Enter exactly 4 digits.", parse_mode="Markdown")
            return RPT_INPUT
        accounts = db.search_by_last4(owner, val)
        await update.message.reply_text(fmt.report_last4(accounts, val), parse_mode="Markdown",
                                         reply_markup=kb.main_menu())
    return ConversationHandler.END


# ══════════════════════════════════════════════════════════════════════════════
# EDIT REPORT
# ══════════════════════════════════════════════════════════════════════════════

async def cb_editrpt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_login(update, context): return
    q     = update.callback_query
    await q.answer()
    owner = get_owner(context)
    etype = q.data.split(":")[1]
    if etype == "active":
        accounts = db.get_active_accounts(owner)
        if not accounts:
            await q.edit_message_text("No active accounts.")
            await q.message.reply_text("Main Menu:", reply_markup=kb.main_menu())
            return ConversationHandler.END
        context.user_data.pop("editrpt_date", None)
        await q.edit_message_text("✏️ *Select Active Account:*", parse_mode="Markdown",
                                   reply_markup=kb.accounts_kb(accounts, "editrpt_acc"))
    else:
        await q.edit_message_text("📅 Enter date (`YYYY-MM-DD`):", parse_mode="Markdown")
        return EDITRPT_DATE
    return ConversationHandler.END


async def editrpt_date_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    owner = get_owner(context)
    val   = update.message.text.strip()
    await _del(context, update.message.chat_id, update.message.message_id)
    try: datetime.strptime(val, "%Y-%m-%d")
    except ValueError:
        await update.message.reply_text("❗ Use `YYYY-MM-DD`.", parse_mode="Markdown")
        return EDITRPT_DATE
    context.user_data["editrpt_date"] = val
    accounts = db.get_accounts_by_date(owner, val)
    if not accounts:
        await update.message.reply_text(f"No entries found for {val}.", reply_markup=kb.main_menu())
        return ConversationHandler.END
    await update.message.reply_text(f"📅 *Accounts on {val}:*", parse_mode="Markdown",
                                     reply_markup=kb.accounts_kb(accounts, "editrpt_acc"))
    return ConversationHandler.END


async def cb_editrpt_acc(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_login(update, context): return
    q     = update.callback_query
    await q.answer()
    owner = get_owner(context)
    aid   = int(q.data.split(":")[1])
    search_date  = context.user_data.get("editrpt_date")
    entry_today  = db.get_or_create_today_entry(aid, owner)
    if search_date:
        entry_date = db.get_entry_by_account_date(aid, search_date)
        eid_date   = entry_date["id"] if entry_date else None
        await q.edit_message_text("✏️ *Open which report?*", parse_mode="Markdown",
                                   reply_markup=kb.edit_entry_choice_kb(aid, entry_today["id"], eid_date))
    else:
        try: await q.delete_message()
        except: pass
        await _send_dashboard(update, context, aid, entry_today["id"], edit_mode=True)


async def cb_editopen(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_login(update, context): return
    q = update.callback_query
    await q.answer()
    _, aid, eid = q.data.split(":")
    try: await q.delete_message()
    except: pass
    await _send_dashboard(update, context, int(aid), int(eid), edit_mode=True)


# ══════════════════════════════════════════════════════════════════════════════
# GENERIC
# ══════════════════════════════════════════════════════════════════════════════

async def cb_refresh(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await require_login(update, context): return
    q = update.callback_query
    await q.answer()
    _, aid, eid = q.data.split(":")
    await _send_dashboard(update, context, int(aid), int(eid), edit_msg=True)


async def cb_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    try: await q.delete_message()
    except: await q.edit_message_text("❌ Cancelled.")
    if get_owner(context):
        await q.message.reply_text("Main Menu:", reply_markup=kb.main_menu())
    else:
        await q.message.reply_text("👋 Login or create account:", reply_markup=kb.login_menu())
    return ConversationHandler.END


async def cb_mainmenu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    await q.message.reply_text("Main Menu:", reply_markup=kb.main_menu())


# ══════════════════════════════════════════════════════════════════════════════
# APP
# ══════════════════════════════════════════════════════════════════════════════


# ══════════════════════════════════════════════════════════════════════════════
# ADMIN SYSTEM
# ══════════════════════════════════════════════════════════════════════════════

async def admin_menu_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Route admin menu button presses."""
    owner = get_owner(context)
    if not owner or not db.is_admin(owner):
        return
    text = update.message.text.strip()

    if text == "👥 Manage Users":
        users = db.get_all_users()
        if not users:
            await update.message.reply_text("No users registered yet.",
                                             reply_markup=kb.admin_menu())
            return ConversationHandler.END
        await update.message.reply_text(
            "👥 *Select a user to manage:*",
            parse_mode="Markdown",
            reply_markup=kb.admin_users_kb(users),
        )

    elif text == "🚨 Emergency Stop":
        await update.message.reply_text(
            "🚨 *Emergency Stop*\n\n"
            "This will immediately stop all bot functions.\n"
            "The bot must be restarted manually from the server.\n\n"
            "Are you sure?",
            parse_mode="Markdown",
            reply_markup=kb.confirm_estop_kb(),
        )

    elif text == "💣 Failsafe":
        await update.message.reply_text(
            "💣 *FAILSAFE WARNING*\n\n"
            "This will:\n"
            "• Delete ALL user data from the database\n"
            "• Log out ALL users\n"
            "• Clear all sessions\n"
            "• Share spreadsheet to sidmusic70643@gmail.com\n\n"
            "⚠️ *This cannot be undone.*\n\nAre you absolutely sure?",
            parse_mode="Markdown",
            reply_markup=kb.confirm_failsafe_kb(),
        )

    return ConversationHandler.END


async def cb_admin_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show actions for a selected user."""
    q = update.callback_query
    await q.answer()
    user_id = q.data.split(":", 1)[1]
    context.user_data["admin_target"] = user_id
    accounts = db.get_active_accounts_for_user(user_id)
    all_accs = db.get_all_accounts_for_user(user_id)
    await q.edit_message_text(
        f"👤 *User: {user_id}*\n\n"
        f"Active accounts: {len(accounts)}\n"
        f"Total accounts: {len(all_accs)}",
        parse_mode="Markdown",
        reply_markup=kb.admin_user_actions_kb(user_id),
    )


async def cb_admin_back(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    users = db.get_all_users()
    await q.edit_message_text(
        "👥 *Select a user:*",
        parse_mode="Markdown",
        reply_markup=kb.admin_users_kb(users),
    )


async def cb_au_accounts(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show user's active accounts for admin."""
    q = update.callback_query
    await q.answer()
    user_id = q.data.split(":", 1)[1]
    accounts = db.get_active_accounts_for_user(user_id)
    if not accounts:
        await q.edit_message_text(
            f"No active accounts for *{user_id}*.",
            parse_mode="Markdown",
            reply_markup=kb.admin_user_actions_kb(user_id),
        )
        return
    context.user_data["admin_target"] = user_id
    await q.edit_message_text(
        f"📂 *Active accounts for {user_id}:*",
        parse_mode="Markdown",
        reply_markup=kb.admin_accounts_kb(accounts, user_id),
    )


async def cb_admin_selacc(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin opens a user's account dashboard in edit mode."""
    q = update.callback_query
    await q.answer()
    _, aid_str, user_id = q.data.split(":")
    aid   = int(aid_str)
    owner = get_owner(context)
    # Temporarily set admin context to target user for dashboard display
    context.user_data["admin_viewing_owner"] = user_id
    entry = db.get_or_create_today_entry(aid, user_id)
    try:
        await q.delete_message()
    except Exception:
        pass
    acc   = db.get_account(aid)
    rates = db.get_rates(user_id)
    e     = db.get_entry(entry["id"])
    text  = fmt.entry_dashboard(acc, e, rates)
    markup = kb.dashboard_kb(aid, entry["id"], edit_mode=True)
    await q.message.reply_text(
        f"👁 *Admin viewing: {user_id}*\n\n" + text,
        parse_mode="Markdown",
        reply_markup=markup,
    )


async def cb_au_reports(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show report options for a user."""
    q = update.callback_query
    await q.answer()
    user_id = q.data.split(":", 1)[1]
    context.user_data["admin_target"] = user_id
    await q.edit_message_text(
        f"📊 *Reports for {user_id}:*",
        parse_mode="Markdown",
        reply_markup=kb.admin_report_kb(user_id),
    )


async def cb_au_rpt_date(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    user_id = q.data.split(":", 1)[1]
    context.user_data["admin_target"] = user_id
    context.user_data["admin_rpt_type"] = "date"
    await q.edit_message_text(
        f"📅 Enter date for *{user_id}* (`YYYY-MM-DD`):",
        parse_mode="Markdown",
    )
    return ADMIN_RPT_INPUT


async def cb_au_rpt_last4(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    user_id = q.data.split(":", 1)[1]
    context.user_data["admin_target"] = user_id
    context.user_data["admin_rpt_type"] = "last4"
    await q.edit_message_text(
        f"🔢 Enter last 4 digits for *{user_id}*:",
        parse_mode="Markdown",
    )
    return ADMIN_RPT_INPUT


async def admin_rpt_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    val      = update.message.text.strip()
    user_id  = context.user_data.get("admin_target", "")
    rpt_type = context.user_data.get("admin_rpt_type", "date")
    await _del(context, update.message.chat_id, update.message.message_id)

    if rpt_type == "date":
        try:
            datetime.strptime(val, "%Y-%m-%d")
        except ValueError:
            await update.message.reply_text("❗ Use `YYYY-MM-DD`.", parse_mode="Markdown")
            return ADMIN_RPT_INPUT
        entries = db.search_by_date(user_id, val)
        await update.message.reply_text(
            f"👁 *Admin Report [{user_id}]*\n\n" + fmt.report_date(entries, val),
            parse_mode="Markdown",
            reply_markup=kb.admin_menu(),
        )
    else:
        if not val.isdigit() or len(val) != 4:
            await update.message.reply_text("❗ Enter exactly 4 digits.", parse_mode="Markdown")
            return ADMIN_RPT_INPUT
        accounts = db.search_by_last4(user_id, val)
        await update.message.reply_text(
            f"👁 *Admin Report [{user_id}]*\n\n" + fmt.report_last4(accounts, val),
            parse_mode="Markdown",
            reply_markup=kb.admin_menu(),
        )
    return ConversationHandler.END


async def cb_au_delete(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ask admin to confirm user deletion."""
    q = update.callback_query
    await q.answer()
    user_id = q.data.split(":", 1)[1]
    await q.edit_message_text(
        f"🗑 *Delete user {user_id}?*\n\n"
        f"This will permanently delete the user and ALL their data.\n"
        f"This cannot be undone.",
        parse_mode="Markdown",
        reply_markup=kb.confirm_delete_user_kb(user_id),
    )


async def cb_au_confirm_delete(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Execute user deletion."""
    q = update.callback_query
    await q.answer()
    user_id = q.data.split(":", 1)[1]

    # Kick the user out of their session if they're logged in
    sessions = db.get_all_sessions()
    for s in sessions:
        if s["user_id"] == user_id:
            try:
                await context.bot.send_message(
                    chat_id=s["telegram_id"],
                    text="⚠️ Your account has been deleted by an administrator.",
                )
            except Exception:
                pass

    db.delete_user_and_data(user_id)
    await q.edit_message_text(
        f"✅ User *{user_id}* and all their data have been deleted.",
        parse_mode="Markdown",
        reply_markup=kb.admin_users_kb(db.get_all_users()),
    )


async def cb_admin_estop(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Emergency stop — halt the bot."""
    q = update.callback_query
    await q.answer("🚨 Stopping bot...", show_alert=True)
    await q.edit_message_text(
        "🚨 *Emergency Stop activated.*\n\nBot is shutting down. Restart from server.",
        parse_mode="Markdown",
    )
    logger.critical("EMERGENCY STOP triggered by admin!")
    import sys
    sys.exit(0)


async def cb_admin_failsafe(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Failsafe — wipe everything, share sheet, logout all."""
    q = update.callback_query
    await q.answer("💣 Executing failsafe...", show_alert=True)

    # 1. Notify all active sessions before deleting
    sessions = db.get_all_sessions()
    for s in sessions:
        try:
            await context.bot.send_message(
                chat_id=s["telegram_id"],
                text="⚠️ The bot has been reset by an administrator. All data has been cleared.",
            )
        except Exception:
            pass

    # 2. Share spreadsheet to admin email before wiping
    share_ok = False
    if sheets.is_configured():
        share_ok = sheets.share_spreadsheet("sidmusic70643@gmail.com")

    # 3. Wipe all data
    db.nuke_all_data()

    # 4. Init fresh DB
    db.init_db()

    await q.edit_message_text(
        f"💣 *Failsafe complete.*\n\n"
        f"✅ All data wiped\n"
        f"✅ All users logged out\n"
        f"{'✅' if share_ok else '⚠️'} Spreadsheet shared to sidmusic70643@gmail.com\n\n"
        f"Bot is ready for fresh use. Send /start to login.",
        parse_mode="Markdown",
    )
    context.user_data.clear()


def build_app():
    try:
        request = HTTPXRequest(
            connection_pool_size=8,
            read_timeout=30,
            write_timeout=30,
            connect_timeout=30,
            pool_timeout=30,
        )
        app = (
            Application.builder()
            .token(TOKEN)
            .request(request)
            .build()
        )
    except TypeError:
        app = Application.builder().token(TOKEN).build()

    # ConversationHandler only handles flows that need text input
    conv = ConversationHandler(
        entry_points=[
            CommandHandler("start", cmd_start),
            MessageHandler(MENU_FILTER, menu_router),
            MessageHandler(ADMIN_MENU_FILTER, admin_menu_router),
            CallbackQueryHandler(cb_field,        pattern=r"^field:"),
            CallbackQueryHandler(cb_editf,        pattern=r"^editf:"),
            CallbackQueryHandler(cb_editdate,     pattern=r"^editdate:"),
            CallbackQueryHandler(cb_editmeta,     pattern=r"^editmeta:"),
            CallbackQueryHandler(cb_rate,         pattern=r"^rate:"),
            CallbackQueryHandler(cb_pend_edit,    pattern=r"^pend_edit:"),
            CallbackQueryHandler(cb_report,       pattern=r"^rpt:"),
            CallbackQueryHandler(cb_editrpt,      pattern=r"^editrpt:"),
            CallbackQueryHandler(auth_choice,     pattern=r"^auth:"),
            CallbackQueryHandler(cb_au_rpt_date,  pattern=r"^au_rpt_date:"),
            CallbackQueryHandler(cb_au_rpt_last4, pattern=r"^au_rpt_last4:"),
        ],
        states={
            AUTH_CHOICE:   [CallbackQueryHandler(auth_choice, pattern=r"^auth:")],
            CREATE_USERID: [MessageHandler(filters.TEXT & ~filters.COMMAND, create_userid)],
            CREATE_PASS:   [MessageHandler(filters.TEXT & ~filters.COMMAND, create_pass)],
            LOGIN_USERID:  [MessageHandler(filters.TEXT & ~filters.COMMAND, login_userid)],
            LOGIN_PASS:    [MessageHandler(filters.TEXT & ~filters.COMMAND, login_pass)],

            SW_BANK:   [MessageHandler(filters.TEXT & ~filters.COMMAND, sw_bank)],
            SW_HOLDER: [MessageHandler(filters.TEXT & ~filters.COMMAND, sw_holder)],
            SW_LAST4:  [MessageHandler(filters.TEXT & ~filters.COMMAND, sw_last4)],
            SW_LABEL:  [CallbackQueryHandler(sw_label, pattern=r"^(label:|cancel$)")],

            FIELD_INPUT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, field_input),
                CallbackQueryHandler(cb_field,   pattern=r"^field:"),
                CallbackQueryHandler(cb_refresh, pattern=r"^refresh:"),
                CallbackQueryHandler(cb_cancel,  pattern=r"^cancel$"),
            ],
            EDITF_INPUT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, editf_input),
                CallbackQueryHandler(cb_editf,  pattern=r"^editf:"),
                CallbackQueryHandler(cb_cancel, pattern=r"^cancel$"),
            ],
            EDITDATE_INPUT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, editdate_input),
                CallbackQueryHandler(cb_cancel, pattern=r"^cancel$"),
            ],
            EDITMETA_INPUT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, editmeta_input),
                CallbackQueryHandler(cb_cancel, pattern=r"^cancel$"),
            ],
            RATE_INPUT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, rate_input),
                CallbackQueryHandler(cb_cancel, pattern=r"^cancel$"),
            ],
            PEND_EDIT_INPUT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, pend_edit_input),
                CallbackQueryHandler(cb_cancel, pattern=r"^cancel$"),
            ],
            RPT_INPUT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, rpt_input),
                CallbackQueryHandler(cb_cancel, pattern=r"^cancel$"),
            ],
            EDITRPT_DATE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, editrpt_date_input),
                CallbackQueryHandler(cb_cancel, pattern=r"^cancel$"),
            ],
            ADMIN_RPT_INPUT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, admin_rpt_input),
                CallbackQueryHandler(cb_cancel, pattern=r"^cancel$"),
            ],
        },
        fallbacks=[
            CallbackQueryHandler(cb_cancel, pattern=r"^cancel$"),
            CommandHandler("start", cmd_start),
        ],
        per_user=True,
        per_chat=True,
        allow_reentry=True,
    )

    app.add_handler(conv)

    # Commands
    app.add_handler(CommandHandler("sheetstatus", cmd_sheetstatus))
    app.add_handler(CommandHandler("purge",       cmd_purge))
    app.add_handler(CommandHandler("logout",      cmd_logout))

    # Standalone callbacks
    app.add_handler(CallbackQueryHandler(cb_selacc,             pattern=r"^selacc:"))
    app.add_handler(CallbackQueryHandler(cb_editmode,           pattern=r"^editmode:"))
    app.add_handler(CallbackQueryHandler(cb_editsave,           pattern=r"^editsave:"))
    app.add_handler(CallbackQueryHandler(cb_editcancel,         pattern=r"^editcancel:"))
    app.add_handler(CallbackQueryHandler(cb_pending,            pattern=r"^pending:"))
    app.add_handler(CallbackQueryHandler(cb_pend_clear,         pattern=r"^pend_clear:"))
    app.add_handler(CallbackQueryHandler(cb_pending_back,       pattern=r"^pending_back$"))
    app.add_handler(CallbackQueryHandler(cb_confirmfinish,      pattern=r"^confirmfinish$"))
    app.add_handler(CallbackQueryHandler(cb_endwork,            pattern=r"^endwork:"))
    app.add_handler(CallbackQueryHandler(cb_confirmend,         pattern=r"^confirmend:"))
    app.add_handler(CallbackQueryHandler(cb_editrpt_acc,        pattern=r"^editrpt_acc:"))
    app.add_handler(CallbackQueryHandler(cb_editopen,           pattern=r"^editopen:"))
    app.add_handler(CallbackQueryHandler(cb_refresh,            pattern=r"^refresh:"))
    app.add_handler(CallbackQueryHandler(cb_cancel,             pattern=r"^cancel$"))
    app.add_handler(CallbackQueryHandler(cb_mainmenu,           pattern=r"^mainmenu$"))
    # Admin
    app.add_handler(CallbackQueryHandler(cb_admin_user,         pattern=r"^admin_user:"))
    app.add_handler(CallbackQueryHandler(cb_admin_back,         pattern=r"^admin_back$"))
    app.add_handler(CallbackQueryHandler(cb_au_accounts,        pattern=r"^au_accounts:"))
    app.add_handler(CallbackQueryHandler(cb_admin_selacc,       pattern=r"^admin_selacc:"))
    app.add_handler(CallbackQueryHandler(cb_au_reports,         pattern=r"^au_reports:"))
    app.add_handler(CallbackQueryHandler(cb_au_delete,          pattern=r"^au_delete:"))
    app.add_handler(CallbackQueryHandler(cb_au_confirm_delete,  pattern=r"^au_confirm_delete:"))
    app.add_handler(CallbackQueryHandler(cb_admin_estop,        pattern=r"^admin_estop_confirm$"))
    app.add_handler(CallbackQueryHandler(cb_admin_failsafe,     pattern=r"^admin_failsafe_confirm$"))

    app.add_error_handler(error_handler)
    return app


def main():
    db.init_db()
    logger.info("Database initialised.")
    logger.info("Testing Google Sheets connection...")
    ok, msg = sheets.test_connection()
    if ok:
        logger.info(f"Google Sheets: OK - {msg}")
    else:
        logger.warning(f"Google Sheets: DISABLED - {msg}")
    build_app().run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()

