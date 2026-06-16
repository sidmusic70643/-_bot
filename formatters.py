def _inr(v) -> str:
    return f"₹{(v or 0):,.2f}"

def _usdt(v) -> str:
    return f"${(v or 0):,.4f} USDT"

def _rate(v) -> str:
    return f"₹{(v or 0):,.2f}/USDT"

def _pnl_emoji(v) -> str:
    return "📈" if (v or 0) >= 0 else "📉"


def account_header(acc) -> str:
    status = "🟢 Active" if acc["status"] == "active" else "🔴 Closed"
    return (
        f"🏦 *{acc['bank_name']}*  [{acc['label']}]\n"
        f"👤 {acc['holder_name']}  |  ****{acc['last4']}\n"
        f"📅 Started: {acc['start_date']}  |  🗓 Days: {acc['days_active']}  |  {status}"
    )


def entry_dashboard(acc, entry: dict, rates: dict = None) -> str:
    v      = entry.get("v_pnl", 0) or 0
    holiday = entry.get("is_holiday", 0)

    lines = [
        account_header(acc),
        f"\n📆 *Entry: {entry['entry_date']}*" + (" 🏖 _(Holiday)_" if holiday else ""),
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        "",
        "💰 *INR*",
        f"  INR Credited:                `{_inr(entry['i_inr_credited'])}`",
        f"  INR Withdrawn:               `{_inr(entry['j_inr_withdrawn'])}`",
        f"  INR Withdrawal Pending:      `{_inr(entry['k_inr_pending'])}`",
        "",
        "🔁 *Transfers*",
        f"  Fund Transferred:            `{_inr(entry['l_fund_transferred'])}`",
        f"  Cash Withdrawn:              `{_inr(entry['m_cash_withdrawn'])}`",
        "",
        "💱 *Conversion*",
        f"  Cash Converted:              `{_inr(entry['o_cash_converted'])}`",
        f"  Total USDT Converted:        `{_usdt(entry['r_usdt_converted'])}`",
        "",
        "📊 *Expenses*",
        f"  INR Expenses:                `{_inr(entry['q_inr_expenses'])}`",
        f"  INR Expenses to USDT:        `{_usdt(entry['n_expenses_usdt'])}`",
        "",
        "✅ *Settlement*",
        f"  Total USDT Pending:          `{_usdt(entry.get('bb_total_usdt_pending', 0))}`",
        f"  Losses (USDT):               `{_usdt(entry.get('aa_losses', 0))}`",
        f"  Total USDT Settled:          `{_usdt(entry['s_usdt_settled'])}`",
        f"  USDT Settlement Pending:     `{_usdt(entry['u_usdt_pending'])}`",
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        f"{_pnl_emoji(v)} *PNL: {_usdt(v)}*",
    ]
    return "\n".join(lines)


def pending_dashboard(acc, entry: dict) -> str:
    k  = entry.get("k_inr_pending", 0) or 0
    bb = entry.get("bb_total_usdt_pending", 0) or 0
    u  = entry.get("u_usdt_pending", 0) or 0
    return "\n".join([
        f"⏳ *Pending — {acc['bank_name']} ****{acc['last4']}*",
        f"📆 Entry: {entry['entry_date']}",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        f"💰 INR Withdrawal Pending:     `{_inr(k)}`",
        f"💎 Total USDT Pending:         `{_usdt(bb)}`",
        f"⏳ USDT Settlement Pending:    `{_usdt(u)}`",
    ])


def rates_display(rates: dict) -> str:
    p = rates.get("conversion_rate", 0) or 0
    t = rates.get("settlement_rate", 0) or 0
    updated = (rates.get("updated_at", "") or "")[:16] or "Never"
    return (
        f"💱 *Global Rates*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📈 Cash to USDT Conversion Rate:  `{_rate(p)}`\n"
        f"🏦 USDT Settlement Rate:          `{_rate(t)}`\n"
        f"🕐 Last updated: {updated}"
    )


def account_summary(acc, totals: dict, entries: list) -> str:
    v = totals.get("total_v", 0) or 0
    lines = [
        "📊 *FINAL ACCOUNT SUMMARY*",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        account_header(acc),
        f"\n📅 Period: `{acc['start_date']}` → `{acc.get('end_date') or 'today'}`",
        f"🗓 Days Active: *{acc['days_active']}*  |  Entries: *{totals.get('entry_count', 0)}*",
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        "💰 *INR TOTALS*",
        f"  INR Credited:            `{_inr(totals.get('total_i'))}`",
        f"  INR Withdrawn:           `{_inr(totals.get('total_j'))}`",
        f"  INR Withdrawal Pending:  `{_inr(totals.get('total_k'))}`",
        "",
        "🔁 *TRANSFER TOTALS*",
        f"  Fund Transferred:        `{_inr(totals.get('total_l'))}`",
        f"  Cash Withdrawn:          `{_inr(totals.get('total_m'))}`",
        "",
        "💱 *CONVERSION TOTALS*",
        f"  Cash Converted:          `{_inr(totals.get('total_o'))}`",
        f"  Total USDT Converted:    `{_usdt(totals.get('total_r'))}`",
        "",
        "📊 *EXPENSE TOTALS*",
        f"  INR Expenses:            `{_inr(totals.get('total_q'))}`",
        f"  INR Expenses to USDT:    `{_usdt(totals.get('total_n'))}`",
        "",
        "✅ *SETTLEMENT TOTALS*",
        f"  Total USDT Pending:      `{_usdt(totals.get('total_bb'))}`",
        f"  Losses (USDT):           `{_usdt(totals.get('total_aa'))}`",
        f"  Total USDT Settled:      `{_usdt(totals.get('total_s'))}`",
        f"  USDT Settlement Pending: `{_usdt(totals.get('total_u'))}`",
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        f"{_pnl_emoji(v)} *TOTAL PNL: {_usdt(v)}*",
    ]
    if entries:
        lines.append("\n📅 *Daily Breakdown:*")
        for e in entries:
            ev  = e.get("v_pnl", 0) or 0
            tag = " 🏖 Holiday" if e.get("is_holiday") else ""
            lines.append(
                f"  `{e['entry_date']}`{tag}  "
                f"PNL:{_usdt(ev)}  "
                f"Credited:{_inr(e['i_inr_credited'])}  "
                f"Settled:{_usdt(e['s_usdt_settled'])}"
            )
    return "\n".join(lines)


def report_date(entries: list, search_date: str) -> str:
    if not entries:
        return f"📋 No entries found for *{search_date}*"
    total_pnl = sum((e.get("v_pnl") or 0) for e in entries)
    lines = [f"📋 *Report — {search_date}*", "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"]
    for e in entries:
        pnl = e.get("v_pnl", 0) or 0
        tag = "🏖 Holiday" if e.get("is_holiday") else ""
        lines += [
            f"🏦 *{e['bank_name']}* ****{e['last4']} [{e['label']}] {tag}",
            f"   👤 {e['holder_name']}  |  {'🟢' if e['status']=='active' else '🔴'}",
            f"   💰 INR Credited:        {_inr(e['i_inr_credited'])}",
            f"   💱 Total USDT Conv:     {_usdt(e['r_usdt_converted'])}",
            f"   ✅ Total USDT Settled:  {_usdt(e['s_usdt_settled'])}",
            f"   {_pnl_emoji(pnl)} PNL:               {_usdt(pnl)}",
            "──────────────────────────────────",
        ]
    lines.append(f"\n🏆 *Grand Total PNL: {_usdt(total_pnl)}*")
    return "\n".join(lines)


def report_last4(accounts: list, last4: str) -> str:
    if not accounts:
        return f"📋 No accounts found for `****{last4}`"
    lines = [f"📋 *Accounts — ****{last4}*", "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"]
    for a in accounts:
        pnl = a.get("total_pnl", 0) or 0
        lines += [
            f"🏦 *{a['bank_name']}* [{a['label']}]  {'🟢' if a['status']=='active' else '🔴'}",
            f"   👤 {a['holder_name']}",
            f"   📅 {a['start_date']} → {a.get('end_date') or 'ongoing'}",
            f"   🗓 Days: {a['days_active']}  |  Entries: {a['entry_count']}",
            f"   {_pnl_emoji(pnl)} Total PNL: {_usdt(pnl)}",
            "──────────────────────────────────",
        ]
    return "\n".join(lines)
