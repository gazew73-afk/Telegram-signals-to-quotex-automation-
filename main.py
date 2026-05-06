"""
╔══════════════════════════════════════════════════════════════╗
║         TELEGRAM SIGNAL → QUOTEX AUTO TRADER BOT            ║
║                                                              ║
║  FULL LOGIC:                                                 ║
║                                                              ║
║  Observe signal 1 → LOSS                                    ║
║  Observe signal 2 → LOSS → BOT ARMED ⚡                     ║
║                                                              ║
║  Signal 3:                                                   ║
║    Trade $5                                                  ║
║    → WIN  → RESET ✅ (ignore signal 4)                      ║
║    → LOSS → instantly retrade $10 (MTG)                     ║
║        → WIN  → RESET ✅ (ignore signal 4)                  ║
║        → LOSS → stay armed, wait for signal 4               ║
║                                                              ║
║  Signal 4 (ONLY if signal 3 lost both steps):               ║
║    Trade $5                                                  ║
║    → WIN  → RESET ✅                                        ║
║    → LOSS → instantly retrade $10 (MTG)                     ║
║        → WIN  → RESET ✅                                    ║
║        → LOSS → RESET ❌ max reached                        ║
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
    """
    Smart asset resolver with 3 fallback levels:
    1. Exact match in ASSET_MAP
    2. Case-insensitive exact match
    3. Fuzzy: strip slashes/spaces and try again
    """
    # Level 1: exact
    if pair_raw in ASSET_MAP:
        return ASSET_MAP[pair_raw]
    # Level 2: uppercase exact
    if pair_raw.upper() in ASSET_MAP:
        return ASSET_MAP[pair_raw.upper()]
    # Level 3: strip slash and spaces then try
    cleaned = pair_raw.replace("/", "").replace(" ", "").upper()
    if cleaned in ASSET_MAP:
        return ASSET_MAP[cleaned]
    # Level 4: check if any key contains the cleaned name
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

# Trade sequence stages
STAGE_IDLE      = "IDLE"        # observing, not armed
STAGE_ARMED     = "ARMED"       # 2 losses seen, ready to trade signal 3
STAGE_SIGNAL4   = "SIGNAL4"     # signal 3 lost BOTH steps, waiting for signal 4
STAGE_TRADING   = "TRADING"     # currently inside a trade sequence

class BotState:
    def __init__(self):
        self.stage              = STAGE_IDLE
        self.consecutive_losses = 0    # observed losses we did NOT trade
        self.session_wins       = 0
        self.session_losses     = 0
        self.session_profit     = 0.0

    def reset(self):
        log.info("🔄 RESET — watching for next 2-loss streak")
        self.stage              = STAGE_IDLE
        self.consecutive_losses = 0

    def on_observed_loss(self):
        """Channel result LOSS for a signal we did not trade."""
        if self.stage not in (STAGE_IDLE, STAGE_ARMED):
            return  # ignore while trading or waiting for signal 4
        self.consecutive_losses += 1
        log.info(f"📉 Observed loss #{self.consecutive_losses}")
        if self.consecutive_losses >= 2:
            log.info("⚡ 2 consecutive losses! ARMED — will trade NEXT signal")
            self.stage = STAGE_ARMED

    def on_observed_win(self):
        """Channel result WIN for a signal we did not trade."""
        if self.stage == STAGE_IDLE:
            if self.consecutive_losses > 0:
                log.info(f"✅ Win observed — resetting streak (was {self.consecutive_losses})")
            self.reset()
        elif self.stage == STAGE_ARMED:
            log.info("✅ Win before we could trade — resetting")
            self.reset()
        # If STAGE_SIGNAL4 or STAGE_TRADING: ignore channel results

    def stats(self):
        return (f"Session: {self.session_wins}W / {self.session_losses}L "
                f"| P&L: ${self.session_profit:+.2f}")


state = BotState()

# ═══════════════════════════════════════════════════
#               SIGNAL & RESULT PARSER
# ═══════════════════════════════════════════════════

def parse_signal(text: str) -> dict | None:
    try:
        if "BUY" not in text.upper() and "SELL" not in text.upper():
            return None
        if "currency pair" not in text.lower():
            return None

        pair_match = re.search(r"Currency Pair[:\s]+(.+?)(?:\n|$)", text, re.IGNORECASE)
        if not pair_match:
            return None
        pair_raw = pair_match.group(1).strip()

        asset = resolve_asset(pair_raw)
        if not asset:
            log.warning(f"⚠️  Unknown asset: '{pair_raw}' — skipping signal")
            return None

        exp_match = re.search(r"Expiration[:\s]+(\d+)\s*Minute", text, re.IGNORECASE)
        duration  = int(exp_match.group(1)) * 60 if exp_match else 60
        direction = "call" if "BUY" in text.upper() else "put"

        entry_match    = re.search(r"Entry\s*[:\s]+(\d{1,2}:\d{2}\s*(?:AM|PM))", text, re.IGNORECASE)
        entry_time_str = entry_match.group(1).strip() if entry_match else None

        return {
            "asset":          asset,
            "asset_raw":      pair_raw,
            "direction":      direction,
            "duration":       duration,
            "entry_time_str": entry_time_str,
        }
    except Exception as e:
        log.error(f"Signal parse error: {e}")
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

quotex_client = None

async def init_quotex() -> bool:
    global quotex_client
    log.info("🔌 Connecting to Quotex...")
    quotex_client = Quotex(email=EMAIL, password=PASSWORD, lang="en")
    check, reason = await quotex_client.connect()
    if not check:
        log.error(f"❌ Quotex connection FAILED: {reason}")
        return False
    await quotex_client.change_account(ACCOUNT_TYPE)
    balance = await quotex_client.get_balance()
    log.info(f"✅ Quotex connected | {ACCOUNT_TYPE} Balance: ${balance:.2f}")
    return True


async def ensure_connected() -> bool:
    global quotex_client
    try:
        if await quotex_client.get_balance() is not None:
            return True
    except Exception:
        pass
    log.warning("⚠️  Reconnecting to Quotex...")
    return await init_quotex()

# ═══════════════════════════════════════════════════
#              TRADE EXECUTOR
# ═══════════════════════════════════════════════════

async def wait_for_candle_boundary():
    """Wait until 2s after the next clean minute boundary."""
    now           = time.time()
    secs_into_min = now % 60
    wait          = (60 - secs_into_min) + 2
    if wait > 58:
        wait += 60
    log.info(f"⏳ Waiting {wait:.1f}s for candle open...")
    await asyncio.sleep(wait)


async def place_one_trade(asset: str, direction: str,
                           duration: int, amount: float) -> bool:
    """Place one trade. Returns True=WIN, False=LOSS."""
    if not await ensure_connected():
        return False

    balance_before = await quotex_client.get_balance()
    log.info(f"🎯 | {asset} | {direction.upper()} | ${amount} | {duration}s")

    status, trade_id = await quotex_client.buy(
        amount=amount, asset=asset,
        direction=direction, duration=duration
    )

    if not status:
        log.error(f"❌ Order rejected: {trade_id}")
        return False

    log.info(f"📌 Placed! ID: {trade_id} | waiting {duration + 3}s...")
    await asyncio.sleep(duration + 3)

    balance_after = await quotex_client.get_balance()
    diff          = balance_after - balance_before

    if diff > 0:
        log.info(f"🏆 WIN +${diff:.2f} | Balance: ${balance_after:.2f}")
        state.session_wins   += 1
        state.session_profit += diff
        return True
    else:
        log.info(f"💔 LOSS ${diff:.2f} | Balance: ${balance_after:.2f}")
        state.session_losses += 1
        state.session_profit += diff
        return False


async def trade_signal_with_mtg(signal: dict, label: str) -> bool:
    """
    Trade one signal with instant MTG on loss.
    Returns True if ANY step wins, False if BOTH steps lose.

    Step 1: Trade BASE_AMOUNT at candle boundary
        WIN  → return True
        LOSS → Step 2: instantly retrade BASE * MTG_MULTIPLIER
            WIN  → return True
            LOSS → return False
    """
    asset     = signal["asset"]
    direction = signal["direction"]
    duration  = signal["duration"]
    mtg_amount = BASE_AMOUNT * MTG_MULTIPLIER

    # ── Step 1 ──────────────────────────────────
    log.info(f"{'━'*52}")
    log.info(f"  {label} STEP 1 → ${BASE_AMOUNT} | {asset} {direction.upper()}")
    log.info(f"{'━'*52}")

    await wait_for_candle_boundary()
    win = await place_one_trade(asset, direction, duration, BASE_AMOUNT)

    if win:
        log.info(f"✅ {label} Step 1 WIN — {state.stats()}")
        return True

    # ── Step 2 (instant MTG) ────────────────────
    log.info(f"{'━'*52}")
    log.info(f"  {label} STEP 2 → INSTANT MTG ${mtg_amount} | {asset} {direction.upper()}")
    log.info(f"{'━'*52}")

    await asyncio.sleep(2)  # tiny buffer then retrade
    win = await place_one_trade(asset, direction, duration, mtg_amount)

    if win:
        log.info(f"✅ {label} Step 2 MTG WIN — {state.stats()}")
        return True
    else:
        log.info(f"❌ {label} Step 2 MTG LOSS — {state.stats()}")
        return False

# ═══════════════════════════════════════════════════
#           SIGNAL 3 SEQUENCE
# ═══════════════════════════════════════════════════

async def handle_signal3(signal: dict):
    """
    Execute signal 3 trade sequence.
    If both steps lose → move to STAGE_SIGNAL4 (wait for signal 4).
    If any step wins  → reset.
    """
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
    """
    Execute signal 4 trade sequence.
    Win or lose → always reset after.
    """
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

    # ── Result message ──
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

    # ── Signal message ──
    signal = parse_signal(text)
    if not signal:
        return

    stage_tag = {
        STAGE_IDLE:    "👀 observing",
        STAGE_ARMED:   "🔫 WILL TRADE (signal 3)",
        STAGE_SIGNAL4: "🔫 WILL TRADE (signal 4)",
        STAGE_TRADING: "⏸️  trading in progress",
    }.get(state.stage, "")

    log.info(
        f"📨 {signal['asset_raw']} | {signal['direction'].upper()} "
        f"| {signal['entry_time_str']} | {stage_tag}"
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
    log.info("   TELEGRAM → QUOTEX SIGNAL BOT")
    log.info("=" * 55)
    log.info(f"   Base Amount  : ${BASE_AMOUNT}")
    log.info(f"   MTG Amount   : ${BASE_AMOUNT * MTG_MULTIPLIER}  (instant retrade on loss)")
    log.info(f"   Account      : {ACCOUNT_TYPE}")
    log.info(f"   Channel      : @{SIGNAL_CHANNEL}")
    log.info("=" * 55)
    log.info("")
    log.info("   FLOW:")
    log.info("   Observe 2 losses → Trade signal 3 ($5)")
    log.info("   Signal 3 loss → instant MTG ($10)")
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
