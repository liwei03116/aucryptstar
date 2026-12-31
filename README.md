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

## Ubuntu deployment

The repository includes a repeatable systemd deployment under `deploy/`.

Configure the server and deploy from PowerShell:

```powershell
$key = "$env:USERPROFILE\.ssh\id_ed25519"
$server = "ubuntu@161.33.237.241"

tar -czf .deploy.tar.gz --exclude=.git --exclude=.venv --exclude=.env --exclude=__pycache__ .
scp -i $key .deploy.tar.gz "${server}:/tmp/aucryptstar.tar.gz"
ssh -i $key $server "sudo mkdir -p /opt/aucryptstar/upload && sudo tar -xzf /tmp/aucryptstar.tar.gz -C /opt/aucryptstar/upload && sudo apt-get update && sudo apt-get install -y rsync && cd / && sudo /bin/bash /opt/aucryptstar/upload/deploy/install.sh"
Remove-Item .deploy.tar.gz
```

Set the Telegram credentials on the server:

```bash
sudo nano /opt/aucryptstar/.env
sudo systemctl restart aucryptstar
sudo journalctl -u aucryptstar -f
```
