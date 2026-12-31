# AU Crypto Star Monitor

Public-market alert monitor for Binance and Bybit perpetual contracts. It sends no trade orders and is intended as a human-in-the-loop Telegram alert tool.

## Alerts

- 5-minute price move above 3.5%, volume above 3x the 12-candle baseline, and 5-minute OI increase above 5%
- Funding rate above 0.15% or below -0.15% with a 15-minute candle wick
- AEDT windows: 11:00-13:00 and 21:00-00:00

## Setup

```powershell
cd C:\Users\liwei\source\repos\aucryptstar
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env`, then start:

```powershell
python monitor.py
```

Run tests:

```powershell
python -m unittest test_monitor.py
```
