# 📊 Accounting Telegram Bot

INR ↔ USDT bank account tracker with daily entries, auto-calculations, and PNL reporting.

---

## ⚡ Setup (3 steps)

### 1. Get a Bot Token
- Open Telegram → search `@BotFather`
- Send `/newbot` → follow the steps → copy the token

### 2. Install dependencies
```bash
pip install python-telegram-bot==21.6
```

### 3. Set token & run
```bash
export BOT_TOKEN="your_token_here"
python bot.py
```

Or edit `bot.py` line 20 directly:
```python
TOKEN = "your_token_here"
```

---

## 📱 Menu Structure

| Button | What it does |
|--------|-------------|
| 🟢 Start Work | Create a new bank account (name, holder, last 4 digits, L1/L2) |
| 📂 Select Account | Open an active account dashboard to add/edit values |
| 🔴 End Work | Close an account and generate final PNL report |
| 📊 Report | Search entries by date or last 4 digits |

---

## 🏦 Account Lifecycle

```
🟢 Start Work          → create account
   ↓
📂 Select Account      → work on it daily (1–7 days)
   ↓ (each day)
   Dashboard → tap field buttons → enter values → auto-calc updates
   ↓ (when done)
🔴 End Work            → final PNL summary → account closed
```

---

## 📋 Dashboard Fields

| Var | Field | Type | Formula |
|-----|-------|------|---------|
| `i` | INR Credited | ✏️ Manual | — |
| `j` | INR Withdrawn | 🤖 Auto | `l + m` |
| `k` | INR Withdrawal Pending | 🤖 Auto | `i - j` |
| `l` | Fund Transferred | ✏️ Manual (optional) | — |
| `m` | Cash Withdrawn | ✏️ Manual | — |
| `o` | Cash Converted | ✏️ Manual | — |
| `p` | Conversion Rate | ✏️ Manual | — |
| `r` | Total USDT Converted | 🤖 Auto | `o ÷ p` |
| `q` | INR Expenses | ✏️ Manual (optional) | — |
| `n` | Expenses → USDT | 🤖 Auto | `q ÷ t` |
| `s` | USDT Settled | ✏️ Manual | — |
| `t` | Settlement Rate | ✏️ Manual | — |
| `u` | USDT Settlement Pending | 🤖 Auto | `(i ÷ t) - s` |
| `v` | PNL | 🤖 Auto | `r - (s + n)` |

---

## 🧮 Calculator Input

Every field supports expressions on top of current value:

| Input | Effect |
|-------|--------|
| `5000` | Set to 5000 |
| `+1000` | Add 1000 to current |
| `-500` | Subtract 500 |
| `*1.05` | Multiply by 1.05 |
| `/83.5` | Divide by 83.5 |

---

## 🔓 Clear Pending Buttons

| Button | Action |
|--------|--------|
| 🔓 Clear INR Pending | Marks all INR as withdrawn (sets `k = 0`) |
| 🔓 Clear USDT Pending | Moves pending USDT into settled (`s = s + u`) |

---

## 📊 Reports

- **By Date** (`YYYY-MM-DD`) — all accounts with entries on that date + grand total PNL
- **By Last 4 Digits** — full history of that account across all sessions

---

## 🗄️ Database

SQLite file: `accounting.db` (auto-created on first run)

| Table | Contents |
|-------|----------|
| `accounts` | Bank info, label, status, dates, days active |
| `entries` | Daily entries per account with all 14 fields |

---

## 📁 File Structure

```
accounting_bot/
├── bot.py          ← Main bot, all handlers & conversation flows
├── database.py     ← SQLite schema, CRUD, formulas
├── formatters.py   ← Message formatting (dashboard, reports, summaries)
├── keyboards.py    ← All inline & reply keyboard layouts
├── requirements.txt
└── README.md
```
