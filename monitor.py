import os
import signal
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable, Optional

import ccxt
import requests
from dotenv import load_dotenv


AEDT = timezone(timedelta(hours=11))
EXCHANGES = ("binance", "bybit")
VOLUME_TIMEFRAME = "5m"
FUNDING_THRESHOLD = 0.0015
PRICE_CHANGE_THRESHOLD = 0.035
VOLUME_MULTIPLIER = 3.0
OI_CHANGE_THRESHOLD = 0.05


@dataclass(frozen=True)
class Signal:
    kind: str
    exchange: str
    symbol: str
    price: float
    reason: str


def is_alert_window(now: datetime) -> bool:
    local = now.astimezone(AEDT)
    minutes = local.hour * 60 + local.minute
    return 660 <= minutes <= 780 or 1260 <= minutes <= 1440


def calculate_candle_change(candles: list[list[float]]) -> float:
    if not candles:
        raise ValueError("candles cannot be empty")
    previous_close = float(candles[0][4])
    latest_close = float(candles[-1][4])
    if previous_close == 0:
        return 0.0
    return latest_close / previous_close - 1.0


def detect_volume_oi_signal(
    exchange: str,
    symbol: str,
    candles: list[list[float]],
    oi_history: list[dict],
) -> Optional[Signal]:
    if len(candles) < 13:
        return None

    latest_close = float(candles[-1][4])
    previous_close = float(candles[-2][4])
    price_change = (latest_close / previous_close) - 1.0 if previous_close else 0.0

    latest_volume = float(candles[-1][5])
    hourly_volume_average = sum(float(c[5]) for c in candles[-13:-1]) / 12.0
    volume_ratio = latest_volume / hourly_volume_average if hourly_volume_average else 0.0

    if len(oi_history) < 2:
        oi_change = 0.0
    else:
        current_oi = float(oi_history[-1].get("openInterest", oi_history[-1].get("openInterestValue", 0)))
        prior_oi = float(oi_history[-2].get("openInterest", oi_history[-2].get("openInterestValue", 0)))
        oi_change = (current_oi / prior_oi - 1.0) if prior_oi else 0.0

    if (
        abs(price_change) > PRICE_CHANGE_THRESHOLD
        and volume_ratio > VOLUME_MULTIPLIER
        and oi_change > OI_CHANGE_THRESHOLD
    ):
        direction = "LONG" if price_change > 0 else "SHORT"
        return Signal(
            kind="VOLUME_OI",
            exchange=exchange,
            symbol=symbol,
            price=latest_close,
            reason=(
                f"{direction} 5m={price_change:.2%}, "
                f"volume={volume_ratio:.1f}x avg, OI={oi_change:.2%}"
            ),
        )
    return None


def detect_funding_signal(
    exchange: str,
    symbol: str,
    candles: list[list[float]],
    funding_rate: Optional[float],
) -> Optional[Signal]:
    if funding_rate is None or abs(funding_rate) <= FUNDING_THRESHOLD or len(candles) < 3:
        return None

    latest = candles[-1]
    latest_open = float(latest[1])
    latest_high = float(latest[2])
    latest_low = float(latest[3])
    latest_close = float(latest[4])
    candle_range = latest_high - latest_low
    if candle_range <= 0:
        return None

    upper_wick = (latest_high - max(latest_open, latest_close)) / candle_range
    lower_wick = (min(latest_open, latest_close) - latest_low) / candle_range
    if abs(upper_wick) > 0.35 or abs(lower_wick) > 0.35:
        direction = "FUNDING_LONG_RISK" if funding_rate > 0 else "FUNDING_SHORT_RISK"
        return Signal(
            kind="FUNDING",
            exchange=exchange,
            symbol=symbol,
            price=latest_close,
            reason=f"{direction}, funding={funding_rate:.3%}, wick={max(upper_wick, lower_wick):.1%}",
        )
    return None


class TelegramNotifier:
    def __init__(self, token: str, chat_id: str) -> None:
        self.token = token
        self.chat_id = chat_id
        self.endpoint = f"https://api.telegram.org/bot{token}/sendMessage"

    def send(self, message: str) -> None:
        if not self.token or not self.chat_id:
            print(f"[ALERT] {message}")
            return
        response = requests.post(
            self.endpoint,
            json={"chat_id": self.chat_id, "text": message, "disable_web_page_preview": True},
            timeout=10,
        )
        response.raise_for_status()


class CryptoMonitor:
    def __init__(self, notifier: TelegramNotifier, poll_interval: int, cooldown: int) -> None:
        self.notifier = notifier
        self.poll_interval = poll_interval
        self.cooldown = cooldown
        self.running = True
        self.last_alert: dict[tuple[str, str, str], float] = {}
        self.markets: dict[str, dict[str, dict]] = {}

    def stop(self, *_: object) -> None:
        self.running = False

    def initialize(self) -> bool:
        for exchange_id in EXCHANGES:
            exchange_class = getattr(ccxt, exchange_id)
            exchange = exchange_class({"enableRateLimit": True})
            try:
                exchange.load_markets()
                swap_markets = {
                    symbol: market
                    for symbol, market in exchange.markets.items()
                    if market.get("swap") and market.get("quote") in ("USDT", "USDC")
                }
                ranked_symbols = set(("BTC/USDT:USDT", "ETH/USDT:USDT", "SOL/USDT:USDT"))
                try:
                    tickers = exchange.fetch_tickers(list(swap_markets))
                    ranked_symbols.update(
                        symbol
                        for symbol, ticker in sorted(
                            tickers.items(),
                            key=lambda item: float(
                                item[1].get("quoteVolume")
                                or item[1].get("baseVolume")
                                or 0
                            ),
                            reverse=True,
                        )[:200]
                    )
                except Exception as exc:
                    print(f"[WARN] {exchange_id}: ticker ranking failed: {exc}")
                    ranked_symbols.update(list(swap_markets)[:200])

                self.markets[exchange_id] = {
                    symbol: market
                    for symbol, market in swap_markets.items()
                    if symbol in ranked_symbols
                }
                print(
                    f"[INFO] {exchange_id}: loaded "
                    f"{len(self.markets[exchange_id])} perpetual markets"
                )
            except Exception as exc:
                print(f"[WARN] {exchange_id}: market load failed: {exc}")
        return bool(self.markets)

    def should_alert(self, signal: Signal) -> bool:
        key = (signal.exchange, signal.symbol, signal.kind)
        now = time.monotonic()
        if now - self.last_alert.get(key, 0.0) < self.cooldown:
            return False
        self.last_alert[key] = now
        return True

    def format_alert(self, signal: Signal) -> str:
        now = datetime.now(AEDT).strftime("%Y-%m-%d %H:%M:%S AEDT")
        return (
            f"Crypto monitor alert\n"
            f"{now}\n"
            f"{signal.exchange.upper()} {signal.symbol}\n"
            f"Type: {signal.kind}\n"
            f"Price: {signal.price:.8f}\n"
            f"{signal.reason}\n"
            "Observation only — verify liquidity and structure before action."
        )

    def inspect_exchange(self, exchange_id: str) -> Iterable[Signal]:
        exchange_class = getattr(ccxt, exchange_id)
        exchange = exchange_class({"enableRateLimit": True})
        markets = self.markets.get(exchange_id, {})
        for symbol in sorted(markets):
            try:
                candles = exchange.fetch_ohlcv(symbol, VOLUME_TIMEFRAME, limit=20)
                if not candles:
                    continue

                oi_history: list[dict] = []
                funding_rate: Optional[float] = None
                if hasattr(exchange, "fetch_open_interest_history"):
                    oi_history = exchange.fetch_open_interest_history(symbol, "5m", limit=2)
                if hasattr(exchange, "fetch_funding_rate"):
                    funding = exchange.fetch_funding_rate(symbol)
                    funding_rate = float(funding.get("fundingRate", 0))

                volume_signal = detect_volume_oi_signal(
                    exchange_id, symbol, candles, oi_history
                )
                if volume_signal:
                    yield volume_signal

                funding_signal = detect_funding_signal(
                    exchange_id, symbol, candles, funding_rate
                )
                if funding_signal:
                    yield funding_signal
            except (ccxt.NetworkError, ccxt.ExchangeError) as exc:
                print(f"[WARN] {exchange_id} {symbol}: {exc}")
            except Exception as exc:
                print(f"[WARN] {exchange_id} {symbol}: unexpected {exc}")

    def run(self) -> None:
        if not self.initialize():
            print("[ERROR] No exchange markets loaded")
            return

        print("[INFO] Monitor started")
        while self.running:
            now = datetime.now(timezone.utc)
            if is_alert_window(now):
                for exchange_id in tuple(self.markets):
                    for signal in self.inspect_exchange(exchange_id):
                        if self.should_alert(signal):
                            try:
                                self.notifier.send(self.format_alert(signal))
                                print(f"[ALERT] {self.format_alert(signal).replace(chr(10), ' | ')}")
                            except Exception as exc:
                                print(f"[ERROR] Telegram send failed: {exc}")
            else:
                print("[INFO] Outside AEDT alert windows")
            time.sleep(self.poll_interval)


def main() -> None:
    load_dotenv()
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    poll_interval = int(os.getenv("POLL_INTERVAL_SECONDS", "30"))
    cooldown = int(os.getenv("DEDUP_COOLDOWN_SECONDS", "900"))

    notifier = TelegramNotifier(token, chat_id)
    monitor = CryptoMonitor(notifier, poll_interval, cooldown)
    signal.signal(signal.SIGINT, monitor.stop)
    signal.signal(signal.SIGTERM, monitor.stop)
    monitor.run()


if __name__ == "__main__":
    main()

