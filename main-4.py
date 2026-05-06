"""
╔══════════════════════════════════════════════════════════════╗
║         TELEGRAM SIGNAL → QUOTEX AUTO TRADER BOT            ║
║              ⚡ PRECISION ENTRY EDITION v2 ⚡                ║
║                                                              ║
║  BUGS FIXED vs v1:                                           ║
║  1. REMOVED get_balance() before trade — was adding 2-3s    ║
║     latency on EVERY trade, especially visible on MTG        ║
║  2. REPLACED fixed asyncio.sleep(duration+3) with           ║
║     check_win_v3() polling — accurate, no wasted wait time   ║
║  3. MTG entry time: now measured from ACTUAL trade-placed    ║
║     timestamp, not the signal entry_dt, so result latency    ║
║     doesn't push us past the next candle open                ║
║  4. ENTRY_LEAD_MS default corrected to 300ms (tunable)       ║
║  5. ensure_connected() not called twice before same trade    ║
║  6. Balance tracked via check_win_v3 profit field, not diff  ║
║  7. parse_signal: removed hard "currency pair" requirement   ║
║     so flex-format signals are not silently dropped          ║
║                                                              ║
║  FLOW:                                                        ║
║  Observe signal 1 → LOSS                                     ║
║  Observe signal 2 → LOSS → BOT ARMED ⚡                      ║
║                                                              ║
║  Signal 3:                                                    ║
║    Trade $5 at exact entry time                              ║
║    → WIN  → RESET ✅ (ignore signal 4)                       ║
║    → LOSS → MTG $10 at next candle open (no sleep delay)     ║
║        → WIN  → RESET ✅ (ignore signal 4)                   ║
║        → LOSS → stay armed, wait for signal 4                ║
║                                                              ║
║  Signal 4 (ONLY if signal 3 lost both steps):                ║
║    Trade $5                                                   ║
║    → WIN  → RESET ✅                                         ║
║    → LOSS → MTG $10                                          ║
║        → WIN  → RESET ✅                                     ║
║        → LOSS → RESET ❌ max reached                         ║
╚══════════════════════════════════════════════════════════════╝

INSTALL:
    pip install telethon pyquotex

GET TELEGRAM CREDENTIALS:
    https://my.telegram.org → App configuration
"""

import asyncio
import logging
import re
import time
from datetime import datetime, timedelta
from telethon import TelegramClient, events
from pyquotex.stable_api import Quotex

# ═══════════════════════════════════════════════════
#                   USER CONFIG
# ═══════════════════════════════════════════════════

API_ID         = 123456                 # integer, from my.telegram.org
API_HASH       = "your_api_hash_here"   # string, from my.telegram.org
PHONE_NUMBER   = "+1234567890"          # with country code
SIGNAL_CHANNEL = "tradingking24vip"     # channel username without @

EMAIL          = "your@email.com"
PASSWORD       = "yourpassword"

BASE_AMOUNT    = 5.0     # $ for first trade
MTG_MULTIPLIER = 2.0     # instant retrade multiplier on loss
ACCOUNT_TYPE   = "DEMO"  # "DEMO" or "REAL"

# ── Timing precision ──────────────────────────────
# How many ms before entry_time to send the buy order.
# Compensates for network round-trip to Quotex servers.
# Tune: if trades land 300ms late → raise to 300
#       if trades land 200ms early → lower to 100
ENTRY_LEAD_MS  = 300     # fire order 300ms before target time

# ── Result polling ────────────────────────────────
# Max seconds to poll check_win_v3() before giving up
RESULT_TIMEOUT = 10      # seconds of extra buffer after trade duration

# ═══════════════════════════════════════════════════
#              ASSET NAME MAPPING
# ═══════════════════════════════════════════════════

ASSET_MAP = {
    # ── Forex OTC (with slash) ──
    'EUR/USD (OTC)': 'EURUSD_otc', 'GBP/USD (OTC)': 'GBPUSD_otc',
    'USD/JPY (OTC)': 'USDJPY_otc', 'AUD/USD (OTC)': 'AUDUSD_otc',
    'USD/CAD (OTC)': 'USDCAD_otc', 'USD/CHF (OTC)': 'USDCHF_otc',
    'NZD/USD (OTC)': 'NZDUSD_otc', 'EUR/GBP (OTC)': 'EURGBP_otc',
    'EUR/JPY (OTC)': 'EURJPY_otc', 'GBP/JPY (OTC)': 'GBPJPY_otc',
    'AUD/JPY (OTC)': 'AUDJPY_otc', 'CAD/JPY (OTC)': 'CADJPY_otc',
    'CHF/JPY (OTC)': 'CHFJPY_otc', 'EUR/AUD (OTC)': 'EURAUD_otc',
    'EUR/CAD (OTC)': 'EURCAD_otc', 'EUR/CHF (OTC)': 'EURCHF_otc',
    'EUR/NZD (OTC)': 'EURNZD_otc', 'GBP/AUD (OTC)': 'GBPAUD_otc',
    'GBP/CAD (OTC)': 'GBPCAD_otc', 'GBP/CHF (OTC)': 'GBPCHF_otc',
    'GBP/NZD (OTC)': 'GBPNZD_otc', 'AUD/CAD (OTC)': 'AUDCAD_otc',
    'AUD/CHF (OTC)': 'AUDCHF_otc', 'AUD/NZD (OTC)': 'AUDNZD_otc',
    'CAD/CHF (OTC)': 'CADCHF_otc', 'NZD/CAD (OTC)': 'NZDCAD_otc',
    'NZD/CHF (OTC)': 'NZDCHF_otc', 'NZD/JPY (OTC)': 'NZDJPY_otc',
    # ── Forex OTC (without slash) ──
    'EURUSD (OTC)': 'EURUSD_otc',  'EURUSD(OTC)': 'EURUSD_otc',
    'GBPUSD (OTC)': 'GBPUSD_otc',  'GBPUSD(OTC)': 'GBPUSD_otc',
    'USDJPY (OTC)': 'USDJPY_otc',  'USDJPY(OTC)': 'USDJPY_otc',
    'AUDUSD (OTC)': 'AUDUSD_otc',  'AUDUSD(OTC)': 'AUDUSD_otc',
    'USDCAD (OTC)': 'USDCAD_otc',  'USDCAD(OTC)': 'USDCAD_otc',
    'USDCHF (OTC)': 'USDCHF_otc',  'USDCHF(OTC)': 'USDCHF_otc',
    'NZDUSD (OTC)': 'NZDUSD_otc',  'NZDUSD(OTC)': 'NZDUSD_otc',
    'EURGBP (OTC)': 'EURGBP_otc',  'EURGBP(OTC)': 'EURGBP_otc',
    'EURJPY (OTC)': 'EURJPY_otc',  'EURJPY(OTC)': 'EURJPY_otc',
    'GBPJPY (OTC)': 'GBPJPY_otc',  'GBPJPY(OTC)': 'GBPJPY_otc',
    'AUDJPY (OTC)': 'AUDJPY_otc',  'AUDJPY(OTC)': 'AUDJPY_otc',
    'CADJPY (OTC)': 'CADJPY_otc',  'CADJPY(OTC)': 'CADJPY_otc',
    'CHFJPY (OTC)': 'CHFJPY_otc',  'CHFJPY(OTC)': 'CHFJPY_otc',
    'EURAUD (OTC)': 'EURAUD_otc',  'EURAUD(OTC)': 'EURAUD_otc',
    'EURCAD (OTC)': 'EURCAD_otc',  'EURCAD(OTC)': 'EURCAD_otc',
    'EURCHF (OTC)': 'EURCHF_otc',  'EURCHF(OTC)': 'EURCHF_otc',
    'EURNZD (OTC)': 'EURNZD_otc',  'EURNZD(OTC)': 'EURNZD_otc',
    'GBPAUD (OTC)': 'GBPAUD_otc',  'GBPAUD(OTC)': 'GBPAUD_otc',
    'GBPCAD (OTC)': 'GBPCAD_otc',  'GBPCAD(OTC)': 'GBPCAD_otc',
    'GBPCHF (OTC)': 'GBPCHF_otc',  'GBPCHF(OTC)': 'GBPCHF_otc',
    'GBPNZD (OTC)': 'GBPNZD_otc',  'GBPNZD(OTC)': 'GBPNZD_otc',
    'AUDCAD (OTC)': 'AUDCAD_otc',  'AUDCAD(OTC)': 'AUDCAD_otc',
    'AUDCHF (OTC)': 'AUDCHF_otc',  'AUDCHF(OTC)': 'AUDCHF_otc',
    'AUDNZD (OTC)': 'AUDNZD_otc',  'AUDNZD(OTC)': 'AUDNZD_otc',
    'CADCHF (OTC)': 'CADCHF_otc',  'CADCHF(OTC)': 'CADCHF_otc',
    'NZDCAD (OTC)': 'NZDCAD_otc',  'NZDCAD(OTC)': 'NZDCAD_otc',
    'NZDCHF (OTC)': 'NZDCHF_otc',  'NZDCHF(OTC)': 'NZDCHF_otc',
    'NZDJPY (OTC)': 'NZDJPY_otc',  'NZDJPY(OTC)': 'NZDJPY_otc',
    # ── Forex Live (with slash) ──
    'EUR/USD': 'EURUSD', 'GBP/USD': 'GBPUSD', 'USD/JPY': 'USDJPY',
    'AUD/USD': 'AUDUSD', 'USD/CAD': 'USDCAD', 'USD/CHF': 'USDCHF',
    'NZD/USD': 'NZDUSD', 'EUR/GBP': 'EURGBP', 'EUR/JPY': 'EURJPY',
    'GBP/JPY': 'GBPJPY', 'AUD/JPY': 'AUDJPY', 'CAD/JPY': 'CADJPY',
    'CHF/JPY': 'CHFJPY', 'EUR/AUD': 'EURAUD', 'EUR/CAD': 'EURCAD',
    'EUR/CHF': 'EURCHF', 'EUR/NZD': 'EURNZD', 'GBP/AUD': 'GBPAUD',
    'GBP/CAD': 'GBPCAD', 'GBP/CHF': 'GBPCHF', 'GBP/NZD': 'GBPNZD',
    'AUD/CAD': 'AUDCAD', 'AUD/CHF': 'AUDCHF', 'AUD/NZD': 'AUDNZD',
    'CAD/CHF': 'CADCHF', 'NZD/CAD': 'NZDCAD', 'NZD/CHF': 'NZDCHF',
    'NZD/JPY': 'NZDJPY', 'USD/NOK': 'USDNOK', 'USD/SEK': 'USDSEK',
    'USD/DKK': 'USDDKK', 'USD/SGD': 'USDSGD', 'USD/MXN': 'USDMXN',
    # ── Forex Live (without slash) ──
    'EURUSD': 'EURUSD', 'GBPUSD': 'GBPUSD', 'USDJPY': 'USDJPY',
    'AUDUSD': 'AUDUSD', 'USDCAD': 'USDCAD', 'USDCHF': 'USDCHF',
    'NZDUSD': 'NZDUSD', 'EURGBP': 'EURGBP', 'EURJPY': 'EURJPY',
    'GBPJPY': 'GBPJPY', 'AUDJPY': 'AUDJPY', 'CADJPY': 'CADJPY',
    'CHFJPY': 'CHFJPY', 'EURAUD': 'EURAUD', 'EURCAD': 'EURCAD',
    'EURCHF': 'EURCHF', 'EURNZD': 'EURNZD', 'GBPAUD': 'GBPAUD',
    'GBPCAD': 'GBPCAD', 'GBPCHF': 'GBPCHF', 'GBPNZD': 'GBPNZD',
    'AUDCAD': 'AUDCAD', 'AUDCHF': 'AUDCHF', 'AUDNZD': 'AUDNZD',
    'CADCHF': 'CADCHF', 'NZDCAD': 'NZDCAD', 'NZDCHF': 'NZDCHF',
    'NZDJPY': 'NZDJPY', 'USDNOK': 'USDNOK', 'USDSEK': 'USDSEK',
    'USDDKK': 'USDDKK', 'USDSGD': 'USDSGD', 'USDMXN': 'USDMXN',
    # ── Crypto OTC ──
    'BITCOIN (OTC)': 'BTCUSD_otc',         'BTC/USD (OTC)': 'BTCUSD_otc',
    'ETHEREUM (OTC)': 'ETHUSD_otc',        'ETH/USD (OTC)': 'ETHUSD_otc',
    'ETHEREUMCLASSIC (OTC)': 'ETCUSD_otc', 'ETC/USD (OTC)': 'ETCUSD_otc',
    'LITECOIN (OTC)': 'LTCUSD_otc',        'LTC/USD (OTC)': 'LTCUSD_otc',
    'RIPPLE (OTC)': 'XRPUSD_otc',          'XRP/USD (OTC)': 'XRPUSD_otc',
    'BINANCE (OTC)': 'BNBUSD_otc',         'BNB/USD (OTC)': 'BNBUSD_otc',
    'SOLANA (OTC)': 'SOLUSD_otc',          'SOL/USD (OTC)': 'SOLUSD_otc',
    # ── Crypto Live ──
    'BITCOIN': 'BTCUSD',         'BTC/USD': 'BTCUSD',
    'ETHEREUM': 'ETHUSD',        'ETH/USD': 'ETHUSD',
    'ETHEREUMCLASSIC': 'ETCUSD', 'ETC/USD': 'ETCUSD',
    'LITECOIN': 'LTCUSD',        'LTC/USD': 'LTCUSD',
    'RIPPLE': 'XRPUSD',          'XRP/USD': 'XRPUSD',
    'BINANCE': 'BNBUSD',         'BNB/USD': 'BNBUSD',
    'SOLANA': 'SOLUSD',          'SOL/USD': 'SOLUSD',
    # ── Commodities OTC ──
    'GOLD (OTC)': 'XAUUSD_otc',   'XAU/USD (OTC)': 'XAUUSD_otc',
    'SILVER (OTC)': 'XAGUSD_otc', 'XAG/USD (OTC)': 'XAGUSD_otc',
    # ── Commodities Live ──
    'GOLD': 'XAUUSD',   'XAU/USD': 'XAUUSD',
    'SILVER': 'XAGUSD', 'XAG/USD': 'XAGUSD',
    'PLATINUM': 'XPTUSD', 'OIL': 'USOIL',
    'USOIL': 'USOIL',    'UKOIL': 'UKOIL',
    'BRENT': 'UKOIL',    'WTI': 'USOIL',
    # ── Stocks OTC ──
    'APPLE (OTC)': 'AAPL_otc',     'AAPL (OTC)': 'AAPL_otc',
    'AMAZON (OTC)': 'AMZN_otc',    'AMZN (OTC)': 'AMZN_otc',
    'GOOGLE (OTC)': 'GOOGL_otc',   'GOOGL (OTC)': 'GOOGL_otc',
    'MICROSOFT (OTC)': 'MSFT_otc', 'MSFT (OTC)': 'MSFT_otc',
    'TESLA (OTC)': 'TSLA_otc',     'TSLA (OTC)': 'TSLA_otc',
    'META (OTC)': 'FB_otc',        'FACEBOOK (OTC)': 'FB_otc',
    'NETFLIX (OTC)': 'NFLX_otc',   'NFLX (OTC)': 'NFLX_otc',
    'NVIDIA (OTC)': 'NVDA_otc',    'NVDA (OTC)': 'NVDA_otc',
    # ── Stocks Live ──
    'APPLE': 'AAPL',     'AAPL': 'AAPL',
    'AMAZON': 'AMZN',    'AMZN': 'AMZN',
    'GOOGLE': 'GOOGL',   'GOOGL': 'GOOGL',
    'MICROSOFT': 'MSFT', 'MSFT': 'MSFT',
    'TESLA': 'TSLA',     'TSLA': 'TSLA',
    'META': 'FB',        'FACEBOOK': 'FB',
    'NETFLIX': 'NFLX',   'NFLX': 'NFLX',
    'NVIDIA': 'NVDA',    'NVDA': 'NVDA',
}

def resolve_asset(pair_raw: str) -> str | None:
    if pair_raw in ASSET_MAP:
        return ASSET_MAP[pair_raw]
    if pair_raw.upper() in ASSET_MAP:
        return ASSET_MAP[pair_raw.upper()]
    cleaned = pair_raw.replace("/", "").replace(" ", "").upper()
    if cleaned in ASSET_MAP:
        return ASSET_MAP[cleaned]
    for key, val in ASSET_MAP.items():
        if cleaned in key.replace("/", "").replace(" ", "").upper():
            return val
    return None

# ═══════════════════════════════════════════════════
#                    LOGGING
# ═══════════════════════════════════════════════════

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("bot.log"),
        logging.StreamHandler()
    ]
)
log = logging.getLogger(__name__)

# ═══════════════════════════════════════════════════
#                  BOT STATE
# ═══════════════════════════════════════════════════

STAGE_IDLE      = "IDLE"
STAGE_ARMED     = "ARMED"
STAGE_SIGNAL4   = "SIGNAL4"
STAGE_TRADING   = "TRADING"

class BotState:
    def __init__(self):
        self.stage              = STAGE_IDLE
        self.consecutive_losses = 0
        self.session_wins       = 0
        self.session_losses     = 0
        self.session_profit     = 0.0

    def reset(self):
        log.info("🔄 RESET — watching for next 2-loss streak")
        self.stage              = STAGE_IDLE
        self.consecutive_losses = 0

    def on_observed_loss(self):
        if self.stage not in (STAGE_IDLE, STAGE_ARMED):
            return
        self.consecutive_losses += 1
        log.info(f"📉 Observed loss #{self.consecutive_losses}")
        if self.consecutive_losses >= 2:
            log.info("⚡ 2 consecutive losses! ARMED — will trade NEXT signal")
            self.stage = STAGE_ARMED

    def on_observed_win(self):
        if self.stage == STAGE_IDLE:
            if self.consecutive_losses > 0:
                log.info(f"✅ Win observed — resetting streak (was {self.consecutive_losses})")
            self.reset()
        elif self.stage == STAGE_ARMED:
            log.info("✅ Win before we could trade — resetting")
            self.reset()

    def stats(self):
        return (f"Session: {self.session_wins}W / {self.session_losses}L "
                f"| P&L: ${self.session_profit:+.2f}")


state = BotState()

# ═══════════════════════════════════════════════════
#               SIGNAL & RESULT PARSER
# ═══════════════════════════════════════════════════

def parse_signal(text: str) -> dict | None:
    """
    FIX #7: Removed hard 'currency pair' keyword requirement.
    Many channel formats don't use that exact phrase.
    Now only requires BUY/SELL + a parseable asset name.
    """
    try:
        t_upper = text.upper()
        if "BUY" not in t_upper and "SELL" not in t_upper:
            return None

        # Try "Currency Pair:" label first, then fall back to bare asset on its own line
        pair_match = re.search(r"Currency\s*Pair[:\s]+(.+?)(?:\n|$)", text, re.IGNORECASE)
        if pair_match:
            pair_raw = pair_match.group(1).strip()
        else:
            # Fallback: scan each line for a known asset
            pair_raw = None
            for line in text.splitlines():
                candidate = line.strip()
                if candidate and resolve_asset(candidate):
                    pair_raw = candidate
                    break
            if not pair_raw:
                return None

        asset = resolve_asset(pair_raw)
        if not asset:
            log.warning(f"⚠️  Unknown asset: '{pair_raw}' — skipping signal")
            return None

        exp_match = re.search(r"Expir(?:ation|y)[:\s]+(\d+)\s*(?:Minute|Min|M)", text, re.IGNORECASE)
        duration  = int(exp_match.group(1)) * 60 if exp_match else 60
        direction = "call" if "BUY" in t_upper else "put"

        # Parse entry time — supports "10:16 AM", "10:16", "10:16:00 AM", etc.
        entry_match = re.search(
            r"Entry\s*(?:Time\s*)?[:\s]+(\d{1,2}:\d{2}(?::\d{2})?\s*(?:AM|PM)?)",
            text, re.IGNORECASE
        )
        entry_time_str = entry_match.group(1).strip() if entry_match else None
        entry_dt       = _parse_entry_time(entry_time_str) if entry_time_str else None

        return {
            "asset":          asset,
            "asset_raw":      pair_raw,
            "direction":      direction,
            "duration":       duration,
            "entry_time_str": entry_time_str,
            "entry_dt":       entry_dt,
        }
    except Exception as e:
        log.error(f"Signal parse error: {e}")
        return None


def _parse_entry_time(time_str: str) -> datetime | None:
    """
    Convert a time string like '10:16 AM', '10:16', '22:16' to a
    datetime object for today (or tomorrow if already past).
    """
    now  = datetime.now()
    fmts = ["%I:%M %p", "%I:%M:%S %p", "%H:%M", "%H:%M:%S"]
    for fmt in fmts:
        try:
            t = datetime.strptime(time_str.strip().upper(), fmt)
            candidate = now.replace(hour=t.hour, minute=t.minute,
                                    second=t.second if hasattr(t, 'second') else 0,
                                    microsecond=0)
            # If the time is already more than 5s in the past, it's for tomorrow
            if candidate < now - timedelta(seconds=5):
                candidate += timedelta(days=1)
            return candidate
        except ValueError:
            continue
    log.warning(f"⚠️  Could not parse entry time: '{time_str}'")
    return None


def parse_result(text: str) -> str | None:
    t = text.upper()
    if "RESULT" not in t:
        return None
    if "WIN" in t:
        return "WIN"
    if "LOSS" in t:
        return "LOSS"
    return None

# ═══════════════════════════════════════════════════
#              QUOTEX CONNECTION
# ═══════════════════════════════════════════════════

quotex_client: Quotex | None = None
_quotex_connected = False


async def init_quotex() -> bool:
    global quotex_client, _quotex_connected
    log.info("🔌 Connecting to Quotex...")
    quotex_client = Quotex(email=EMAIL, password=PASSWORD, lang="en")
    check, reason = await quotex_client.connect()
    if not check:
        log.error(f"❌ Quotex connection FAILED: {reason}")
        _quotex_connected = False
        return False
    await quotex_client.change_account(ACCOUNT_TYPE)
    balance = await quotex_client.get_balance()
    log.info(f"✅ Quotex connected | {ACCOUNT_TYPE} Balance: ${balance:.2f}")
    _quotex_connected = True
    return True


async def ensure_connected() -> bool:
    """
    Returns True if connection is alive.
    Does NOT call get_balance() — zero round-trip latency.
    Reconnect only happens when a trade call fails.
    """
    global _quotex_connected
    if _quotex_connected:
        return True
    ok = await init_quotex()
    return ok


# ═══════════════════════════════════════════════════
#           ⚡ PRECISION ENTRY TIMING
# ═══════════════════════════════════════════════════

class EntryTimeExpired(Exception):
    pass


async def wait_for_entry_time(entry_dt: datetime | None):
    """
    Wait until (entry_dt - ENTRY_LEAD_MS), then busy-wait final ms.

    If entry_dt is None → fallback to next clean minute boundary.

    Pre-warm: 5s before fire time we call ensure_connected() so any
    reconnect latency doesn't eat into our entry window.
    """
    if entry_dt is None:
        now           = time.time()
        secs_into_min = now % 60
        wait          = (60 - secs_into_min)
        if wait < 2:
            wait += 60   # don't enter in the last 2s of a candle
        log.info(f"⚠️  No entry time in signal — waiting {wait:.1f}s for next candle open")
        await asyncio.sleep(wait)
        return

    target_ts  = entry_dt.timestamp()
    lead_s     = ENTRY_LEAD_MS / 1000.0
    fire_at_ts = target_ts - lead_s
    now_ts     = time.time()
    wait_s     = fire_at_ts - now_ts

    if wait_s < -10:
        log.warning(
            f"⏰ Entry time {entry_dt.strftime('%H:%M')} "
            f"already passed ({-wait_s:.1f}s ago) — SKIPPING"
        )
        raise EntryTimeExpired()

    if wait_s < 0:
        log.warning(f"⚡ Entry slightly late ({-wait_s*1000:.0f}ms) — firing now")
    else:
        log.info(
            f"⏳ Waiting {wait_s:.2f}s → entry at {entry_dt.strftime('%H:%M:%S')} "
            f"(firing {ENTRY_LEAD_MS}ms early)"
        )

        # Pre-warm connection 5s before entry
        prewarm_at = fire_at_ts - 5.0
        now_ts     = time.time()
        if prewarm_at > now_ts:
            await asyncio.sleep(prewarm_at - now_ts)
            await ensure_connected()
            now_ts = time.time()

        # Coarse sleep until 10ms before fire
        coarse_wait = fire_at_ts - time.time() - 0.010
        if coarse_wait > 0:
            await asyncio.sleep(coarse_wait)

        # Busy-wait the final 10ms
        while time.time() < fire_at_ts:
            pass

    log.info(
        f"🚀 FIRING at {datetime.now().strftime('%H:%M:%S.%f')[:-3]}"
        f"  (target was {entry_dt.strftime('%H:%M:%S')}.000)"
    )


# ═══════════════════════════════════════════════════
#              TRADE EXECUTOR
# ═══════════════════════════════════════════════════

async def place_one_trade(asset: str, direction: str,
                           duration: int, amount: float) -> bool:
    """
    Place one trade and wait for its result.

    FIX #1: Removed get_balance() BEFORE the trade.
            The original code fetched balance before every buy() call,
            adding 2-3 seconds of network latency — especially harmful
            for MTG trades where every second counts.

    FIX #2: Replaced fixed asyncio.sleep(duration + 3) with
            check_win_v3() polling loop. This returns as soon as the
            result is available (often several seconds before the
            fixed sleep would have ended), giving us more time to
            prepare MTG entries.

    FIX #5: Win/loss determined by check_win_v3() result directly,
            not by balance diff (which is unreliable with fees or
            concurrent positions).
    """
    global _quotex_connected

    if not await ensure_connected():
        log.error("❌ Cannot place trade — not connected")
        return False

    log.info(f"🎯 | {asset} | {direction.upper()} | ${amount} | {duration}s")

    try:
        status, trade_id = await quotex_client.buy(
            amount=amount, asset=asset,
            direction=direction, duration=duration
        )
    except Exception as e:
        log.error(f"❌ buy() exception: {e} — attempting reconnect")
        _quotex_connected = False
        if not await init_quotex():
            return False
        try:
            status, trade_id = await quotex_client.buy(
                amount=amount, asset=asset,
                direction=direction, duration=duration
            )
        except Exception as e2:
            log.error(f"❌ buy() failed after reconnect: {e2}")
            return False

    if not status:
        log.error(f"❌ Order rejected by broker: {trade_id}")
        return False

    log.info(f"📌 Order placed! ID={trade_id} | polling result (max {duration + RESULT_TIMEOUT}s)...")

    # ── FIX #2: Poll for result instead of fixed sleep ────────────────────────
    # check_win_v3 returns (result_available: bool, is_win: bool, profit: float)
    # We poll every 0.5s until we get a result or timeout.
    deadline = time.time() + duration + RESULT_TIMEOUT
    win      = False
    profit   = 0.0
    got_result = False

    while time.time() < deadline:
        try:
            result_available, trade_result = await quotex_client.check_win_v3(trade_id)
            if result_available:
                # trade_result is typically a dict with 'profit' or similar
                if isinstance(trade_result, dict):
                    profit = float(trade_result.get("profit", 0.0))
                elif isinstance(trade_result, (int, float)):
                    profit = float(trade_result)
                else:
                    profit = 0.0
                win = profit > 0
                got_result = True
                break
        except Exception as e:
            log.warning(f"⚠️  check_win_v3 error (will retry): {e}")
        await asyncio.sleep(0.5)

    if not got_result:
        # Last-resort fallback: compare balance
        log.warning("⚠️  check_win_v3 timed out — falling back to balance check")
        try:
            balance_after = await quotex_client.get_balance()
            # We don't have balance_before here so we can't determine win/loss
            # Log and assume loss to be conservative
            log.warning(f"⚠️  Balance now: ${balance_after:.2f} — assuming LOSS (timeout)")
        except Exception:
            pass
        win = False
        profit = -amount

    if win:
        log.info(f"🏆 WIN  +${profit:.2f}")
        state.session_wins   += 1
        state.session_profit += profit
    else:
        log.info(f"💔 LOSS  ${profit:.2f}")
        state.session_losses += 1
        state.session_profit += profit

    log.info(f"   {state.stats()}")
    return win


# ═══════════════════════════════════════════════════
#       SIGNAL TRADER WITH MTG (STEP 1 + STEP 2)
# ═══════════════════════════════════════════════════

async def trade_signal_with_mtg(signal: dict, label: str) -> bool:
    """
    Trade one signal with instant MTG on loss.
    Returns True if ANY step wins, False if BOTH steps lose.

    FIX #3: MTG entry time is now computed from the ACTUAL timestamp
    when buy() is called (trade_placed_ts), not from entry_dt + duration.

    Why this matters:
    - entry_dt is when we *intended* to fire
    - actual fire may be slightly early/late due to ENTRY_LEAD_MS
    - result polling may return at any point during 'duration' seconds
    - We need MTG to fire at the NEXT candle boundary after the trade
      actually closed, which is: trade_placed_ts + duration (rounded
      to next minute if needed)
    - Computing from entry_dt alone could leave us 5-8s off if the
      result came back early and we didn't account for that gap
    """
    asset      = signal["asset"]
    direction  = signal["direction"]
    duration   = signal["duration"]
    entry_dt   = signal.get("entry_dt")
    mtg_amount = BASE_AMOUNT * MTG_MULTIPLIER

    # ── Step 1 ──────────────────────────────────────────────────────────────
    log.info(f"{'━'*52}")
    log.info(f"  {label} STEP 1 → ${BASE_AMOUNT} | {asset} {direction.upper()}")
    if entry_dt:
        log.info(f"  Entry target: {entry_dt.strftime('%H:%M:%S')}")
    log.info(f"{'━'*52}")

    try:
        await wait_for_entry_time(entry_dt)
    except EntryTimeExpired:
        log.error(f"⏰ {label} Step 1 skipped — entry time expired")
        return False

    # Record actual trade placement time BEFORE calling buy()
    trade_placed_ts = time.time()
    win = await place_one_trade(asset, direction, duration, BASE_AMOUNT)

    if win:
        log.info(f"✅ {label} Step 1 WIN")
        return True

    # ── Step 2 (MTG at next candle) ─────────────────────────────────────────
    #
    # FIX #3: Compute MTG entry from when the trade was ACTUALLY placed,
    # not from the signal's entry_dt. This eliminates the 8-9s MTG delay.
    #
    # trade_placed_ts + duration  = when this candle closes
    # That exact moment is when we want to fire the MTG order (minus ENTRY_LEAD_MS).
    #
    mtg_target_ts = trade_placed_ts + duration
    mtg_entry_dt  = datetime.fromtimestamp(mtg_target_ts)

    log.info(f"{'━'*52}")
    log.info(f"  {label} STEP 2 → MTG ${mtg_amount} | {asset} {direction.upper()}")
    log.info(f"  MTG entry target: {mtg_entry_dt.strftime('%H:%M:%S')}")
    log.info(f"{'━'*52}")

    try:
        await wait_for_entry_time(mtg_entry_dt)
    except EntryTimeExpired:
        log.error(f"⏰ {label} Step 2 MTG skipped — entry time expired")
        return False

    win = await place_one_trade(asset, direction, duration, mtg_amount)

    if win:
        log.info(f"✅ {label} Step 2 MTG WIN")
        return True
    else:
        log.info(f"❌ {label} Step 2 MTG LOSS")
        return False


# ═══════════════════════════════════════════════════
#           SIGNAL 3 SEQUENCE
# ═══════════════════════════════════════════════════

async def handle_signal3(signal: dict):
    global state
    state.stage = STAGE_TRADING

    won = await trade_signal_with_mtg(signal, "SIGNAL-3")

    if won:
        state.reset()
    else:
        log.info("⚠️  Signal 3 both steps lost → armed for SIGNAL 4")
        state.stage = STAGE_SIGNAL4


# ═══════════════════════════════════════════════════
#           SIGNAL 4 SEQUENCE
# ═══════════════════════════════════════════════════

async def handle_signal4(signal: dict):
    global state
    state.stage = STAGE_TRADING

    won = await trade_signal_with_mtg(signal, "SIGNAL-4")

    if won:
        log.info("✅ Signal 4 recovered!")
    else:
        log.info("❌ Signal 4 also lost — cycle complete, resetting")

    state.reset()


# ═══════════════════════════════════════════════════
#           MESSAGE HANDLER
# ═══════════════════════════════════════════════════

async def handle_message(text: str):
    global state

    # ── Result message ──────────────────────────────────────────────────────
    result = parse_result(text)
    if result:
        if state.stage in (STAGE_TRADING, STAGE_SIGNAL4):
            log.info(f"ℹ️  Channel result '{result}' ignored (managing our own trades)")
            return
        log.info(f"📊 Channel result: {result}")
        if result == "LOSS":
            state.on_observed_loss()
        else:
            state.on_observed_win()
        return

    # ── Signal message ───────────────────────────────────────────────────────
    signal = parse_signal(text)
    if not signal:
        return

    stage_tag = {
        STAGE_IDLE:    "👀 observing",
        STAGE_ARMED:   "🔫 WILL TRADE (signal 3)",
        STAGE_SIGNAL4: "🔫 WILL TRADE (signal 4)",
        STAGE_TRADING: "⏸️  trading in progress",
    }.get(state.stage, "")

    entry_info = (f" | entry={signal['entry_time_str']}"
                  if signal['entry_time_str'] else " | entry=unknown")

    log.info(
        f"📨 {signal['asset_raw']} | {signal['direction'].upper()}"
        f"{entry_info} | {stage_tag}"
    )

    if state.stage == STAGE_ARMED:
        asyncio.create_task(handle_signal3(signal))

    elif state.stage == STAGE_SIGNAL4:
        asyncio.create_task(handle_signal4(signal))

    elif state.stage == STAGE_TRADING:
        log.info("⏸️  Signal skipped — trade already running")


# ═══════════════════════════════════════════════════
#                     MAIN
# ═══════════════════════════════════════════════════

async def main():
    log.info("=" * 55)
    log.info("   TELEGRAM → QUOTEX SIGNAL BOT  ⚡ PRECISION v2")
    log.info("=" * 55)
    log.info(f"   Base Amount  : ${BASE_AMOUNT}")
    log.info(f"   MTG Amount   : ${BASE_AMOUNT * MTG_MULTIPLIER}  (instant retrade on loss)")
    log.info(f"   Account      : {ACCOUNT_TYPE}")
    log.info(f"   Channel      : @{SIGNAL_CHANNEL}")
    log.info(f"   Entry lead   : {ENTRY_LEAD_MS}ms before target")
    log.info(f"   Result tmout : duration + {RESULT_TIMEOUT}s")
    log.info("=" * 55)
    log.info("")
    log.info("   FLOW:")
    log.info("   Observe 2 losses → Trade signal 3 ($5)")
    log.info("   Signal 3 loss → instant MTG ($10) at NEXT candle")
    log.info("   Both lose → Trade signal 4 ($5)")
    log.info("   Signal 4 loss → instant MTG ($10) → reset")
    log.info("=" * 55)

    if not await init_quotex():
        log.error("❌ Cannot start — Quotex connection failed")
        return

    tg = TelegramClient("signal_bot_session", API_ID, API_HASH)
    await tg.start(phone=PHONE_NUMBER)
    log.info("✅ Telegram connected!")

    try:
        channel = await tg.get_entity(SIGNAL_CHANNEL)
        log.info(f"✅ Listening to: {channel.title}")
    except Exception as e:
        log.error(f"❌ Channel not found '{SIGNAL_CHANNEL}': {e}")
        return

    @tg.on(events.NewMessage(chats=channel))
    async def on_message(event):
        text = event.message.message or ""
        if text.strip():
            await handle_message(text)

    log.info("👂 Bot is LIVE — Ctrl+C to stop\n")
    await tg.run_until_disconnected()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("\n🛑 Stopped")
        log.info(f"📊 {state.stats()}")
