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

CONNECT_RETRIES = 5
CONNECT_TIMEOUT = 30
API_TIMEOUT     = 35
RESULT_TIMEOUT_BUFFER = 20
RECONNECT_DELAY = 5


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

ASSET_ALIASES = {}

def normalize_asset_name(value: str | None) -> str:
    """Return a comparison-safe asset key from a signal or pyquotex name."""
    if not value:
        return ""
    cleaned = value.upper()
    cleaned = cleaned.replace("–", "-").replace("—", "-")
    cleaned = re.sub(r"[\u200b\u200c\u200d\ufeff]", "", cleaned)
    cleaned = re.sub(r"[^A-Z0-9/()_ -]", " ", cleaned)
    cleaned = re.sub(r"\bOTC\b", " OTC ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return re.sub(r"[^A-Z0-9]", "", cleaned)


def _alias_keys(*values: str) -> set[str]:
    return {key for value in values if (key := normalize_asset_name(value))}


def register_asset_aliases(display_name: str, asset_code: str) -> None:
    """Add every common spelling for one Quotex instrument to the resolver cache."""
    if not display_name or not asset_code:
        return

    code = asset_code.strip()
    display = display_name.replace("\n", " ").strip()
    compact_code = code.replace("_otc", "").replace("_OTC", "")
    is_otc = "_otc" in code.lower() or "OTC" in display.upper()

    aliases = {display, code, compact_code}
    if is_otc:
        aliases.update({
            f"{compact_code} OTC",
            f"{compact_code} (OTC)",
            f"{compact_code}_otc",
        })

    if len(compact_code) == 6 and compact_code.isalpha():
        slash = f"{compact_code[:3]}/{compact_code[3:]}"
        aliases.add(slash)
        if is_otc:
            aliases.update({f"{slash} OTC", f"{slash} (OTC)"})

    for key in _alias_keys(*aliases):
        ASSET_ALIASES[key] = code


for _display, _code in ASSET_MAP.items():
    register_asset_aliases(_display, _code)


def refresh_asset_aliases_from_quotex() -> int:
    """Import live instrument names from pyquotex after connecting."""
    if not quotex_client:
        return 0
    try:
        assets = quotex_client.get_all_asset_name() or []
    except Exception as exc:
        log.warning(f"⚠️  Could not read Quotex asset list: {exc}")
        return 0

    count = 0
    for item in assets:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        asset_code = str(item[0]).strip()
        display_name = str(item[1]).strip()
        if asset_code:
            register_asset_aliases(display_name, asset_code)
            count += 1
    return count


def extract_pair_raw(text: str) -> str | None:
    """Extract the pair/asset line from common Telegram signal formats."""
    patterns = [
        r"(?:Currency\s*Pair|Currency|Pair|Asset|Symbol)\s*[:：\-➡>]*\s*([^\n\r]+)",
        r"(?:💷|💱|📊|🏦)\s*([^\n\r]+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            candidate = clean_pair_raw(match.group(1))
            if candidate:
                return candidate

    # Fallback for compact messages like "EUR/USD OTC BUY" or "EURUSD-OTC CALL".
    match = re.search(
        r"\b([A-Z]{3}\s*/?\s*[A-Z]{3}|BTC\s*/?\s*USD|ETH\s*/?\s*USD|XAU\s*/?\s*USD|XAG\s*/?\s*USD)\b\s*(?:\(?\s*OTC\s*\)?)?",
        text,
        re.IGNORECASE,
    )
    if match:
        tail = text[match.start():match.end()]
        otc_after = re.match(r"\s*\(?\s*OTC\s*\)?", text[match.end():], re.IGNORECASE)
        if otc_after:
            tail += otc_after.group(0)
        return clean_pair_raw(tail)
    return None


def clean_pair_raw(value: str) -> str | None:
    """Remove emojis, labels, trade words, and payout text around an asset name."""
    if not value:
        return None
    value = value.split("\n", 1)[0]
    value = re.sub(r"(?i)\b(BUY|SELL|CALL|PUT|UP|DOWN|HIGHER|LOWER|EXPIRATION|ENTRY|TIME)\b.*$", "", value)
    value = re.sub(r"\d+(?:\.\d+)?\s*%.*$", "", value)
    value = re.sub(r"[✅☑️✔️❌🔴🟢🟡🔥🚀⭐️•|]+", " ", value)
    value = re.sub(r"\s+", " ", value).strip(" :-–—➡>\t")
    return value or None


def resolve_asset(pair_raw: str) -> str | None:
    """
    Smart asset resolver using static aliases plus live Quotex instruments.

    Handles slash/no-slash pairs, OTC variants, emojis, different separators,
    and display names returned by pyquotex.
    """
    pair_raw = clean_pair_raw(pair_raw) or ""
    normalized = normalize_asset_name(pair_raw)
    base = re.sub(r"OTC$", "", normalized)
    wants_otc = "OTC" in normalized

    ordered_keys: list[str] = []
    if wants_otc and base:
        ordered_keys.extend([f"{base}OTC", f"{base}_OTC"])
    ordered_keys.append(normalized)
    if base and not wants_otc:
        ordered_keys.append(base)
    elif base:
        ordered_keys.append(base)

    seen = set()
    for key in ordered_keys:
        key = normalize_asset_name(key)
        if not key or key in seen:
            continue
        seen.add(key)
        if key in ASSET_ALIASES:
            return ASSET_ALIASES[key]

    # Last-chance fuzzy match, but prefer exact-ish aliases to avoid wrong pairs.
    fuzzy_keys = [key for key in ordered_keys if len(normalize_asset_name(key)) >= 5]
    for key in fuzzy_keys:
        normalized_key = normalize_asset_name(key)
        matches = [
            (alias, asset_code)
            for alias, asset_code in ASSET_ALIASES.items()
            if normalized_key == alias or normalized_key in alias or alias in normalized_key
        ]
        if wants_otc:
            matches.sort(key=lambda item: ("OTC" not in item[0], len(item[0])))
        else:
            matches.sort(key=lambda item: ("OTC" in item[0], len(item[0])))
        if matches:
            return matches[0][1]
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
        text_upper = text.upper()
        direction_match = re.search(r"\b(BUY|CALL|UP|HIGHER|SELL|PUT|DOWN|LOWER)\b", text_upper)
        if not direction_match:
            return None

        pair_raw = extract_pair_raw(text)
        if not pair_raw:
            return None

        asset = resolve_asset(pair_raw)
        if not asset:
            log.warning(f"⚠️  Unknown asset: '{pair_raw}' — no Quotex alias found; skipping signal")
            return None

        exp_match = re.search(r"(?:Expiration|Expiry|Duration|Time)\s*[:：\-]*\s*(\d+)\s*(?:M|MIN|MINUTE|MINUTES)\b", text, re.IGNORECASE)
        duration  = int(exp_match.group(1)) * 60 if exp_match else 60
        direction = "call" if direction_match.group(1) in {"BUY", "CALL", "UP", "HIGHER"} else "put"

        entry_match    = re.search(r"Entry\s*[:：\s-]+(\d{1,2}:\d{2}\s*(?:AM|PM)?)", text, re.IGNORECASE)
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
trade_lock = asyncio.Lock()


def quotex_account_mode() -> str:
    return "REAL" if ACCOUNT_TYPE.upper() == "REAL" else "PRACTICE"


async def call_with_timeout(awaitable, timeout: int = API_TIMEOUT, label: str = "Quotex call"):
    try:
        return await asyncio.wait_for(awaitable, timeout=timeout)
    except asyncio.TimeoutError:
        log.error(f"⏱️  {label} timed out after {timeout}s")
        raise


async def init_quotex() -> bool:
    global quotex_client
    for attempt in range(1, CONNECT_RETRIES + 1):
        try:
            log.info(f"🔌 Connecting to Quotex... attempt {attempt}/{CONNECT_RETRIES}")
            quotex_client = Quotex(email=EMAIL, password=PASSWORD, lang="en")
            check, reason = await call_with_timeout(
                quotex_client.connect(), CONNECT_TIMEOUT, "Quotex connect"
            )
            if not check:
                log.error(f"❌ Quotex connection FAILED: {reason}")
                await asyncio.sleep(RECONNECT_DELAY)
                continue

            await call_with_timeout(
                quotex_client.change_account(quotex_account_mode()), API_TIMEOUT, "Quotex account switch"
            )
            refreshed = refresh_asset_aliases_from_quotex()
            if refreshed:
                log.info(f"📚 Loaded {refreshed} Quotex instruments for pair resolving")
            else:
                log.warning("⚠️  Quotex instrument list not ready; static pair aliases will be used")

            balance = await call_with_timeout(quotex_client.get_balance(), API_TIMEOUT, "Quotex balance")
            log.info(f"✅ Quotex connected | {ACCOUNT_TYPE} Balance: ${balance:.2f}")
            return True
        except Exception as exc:
            log.error(f"❌ Quotex connect error: {exc}")
            if attempt < CONNECT_RETRIES:
                await asyncio.sleep(RECONNECT_DELAY)

    return False


async def ensure_connected() -> bool:
    global quotex_client
    try:
        if quotex_client and await call_with_timeout(
            quotex_client.check_connect(), API_TIMEOUT, "Quotex health check"
        ):
            return True
    except Exception:
        pass

    try:
        if quotex_client and await call_with_timeout(
            quotex_client.get_balance(), API_TIMEOUT, "Quotex balance check"
        ) is not None:
            return True
    except Exception:
        pass

    log.warning("⚠️  Reconnecting to Quotex...")
    return await init_quotex()


async def get_tradeable_asset(asset: str) -> str | None:
    """Validate an asset with Quotex and switch to the open OTC/live variant if needed."""
    if not await ensure_connected():
        return None
    try:
        asset_name, asset_data = await call_with_timeout(
            quotex_client.get_available_asset(asset, force_open=True), API_TIMEOUT, f"asset availability {asset}"
        )
        if asset_data and len(asset_data) >= 3 and asset_data[2]:
            if asset_name != asset:
                log.info(f"🔁 Asset switched to open variant: {asset} → {asset_name}")
            return asset_name
        log.warning(f"⚠️  Asset closed or unavailable on Quotex: {asset} ({asset_data})")
        return None
    except AttributeError:
        # Older pyquotex versions do not expose get_available_asset; try the resolved symbol directly.
        return asset
    except Exception as exc:
        log.warning(f"⚠️  Could not verify asset {asset}: {exc}")
        return asset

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
                           duration: int, amount: float) -> bool | None:
    """Place one trade. Returns True=WIN, False=LOSS, None=not placed/unknown."""
    trade_asset = await get_tradeable_asset(asset)
    if not trade_asset:
        return None

    try:
        balance_before = await call_with_timeout(quotex_client.get_balance(), API_TIMEOUT, "balance before trade")
        log.info(f"🎯 | {trade_asset} | {direction.upper()} | ${amount} | {duration}s")

        status, buy_info = await call_with_timeout(
            quotex_client.buy(amount=amount, asset=trade_asset, direction=direction, duration=duration),
            API_TIMEOUT,
            f"buy {trade_asset}",
        )

        if not status:
            log.error(f"❌ Order rejected: {buy_info}")
            await ensure_connected()
            return None

        trade_id = buy_info.get("id") if isinstance(buy_info, dict) else buy_info
        if not trade_id:
            log.error(f"❌ Order accepted without trade id: {buy_info}")
            return None

        log.info(f"📌 Placed! ID: {trade_id} | waiting for result...")
        result = await call_with_timeout(
            quotex_client.check_win(trade_id),
            duration + RESULT_TIMEOUT_BUFFER,
            f"trade result {trade_id}",
        )

        win_status = result
        profit = None
        if isinstance(result, tuple):
            win_status, profit = result[0], result[1] if len(result) > 1 else None

        if isinstance(win_status, str):
            is_win = win_status.lower() == "win"
        else:
            is_win = bool(win_status)

        if profit is None:
            try:
                profit = quotex_client.get_profit()
            except Exception:
                balance_after = await call_with_timeout(quotex_client.get_balance(), API_TIMEOUT, "balance after trade")
                profit = balance_after - balance_before
        else:
            try:
                balance_after = await call_with_timeout(quotex_client.get_balance(), API_TIMEOUT, "balance after trade")
            except Exception:
                balance_after = balance_before + float(profit)

        profit = float(profit or 0)
        if is_win:
            log.info(f"🏆 WIN +${profit:.2f} | Balance: ${balance_after:.2f}")
            state.session_wins   += 1
            state.session_profit += profit
            return True

        log.info(f"💔 LOSS ${profit:.2f} | Balance: ${balance_after:.2f}")
        state.session_losses += 1
        state.session_profit += profit
        return False
    except asyncio.TimeoutError:
        await ensure_connected()
        return None
    except Exception as exc:
        log.error(f"❌ Trade execution error for {asset}: {exc}")
        await ensure_connected()
        return None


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

    if win is None:
        log.warning(f"⚠️  {label} Step 1 result unknown/not placed — aborting this signal")
        return None
    if win:
        log.info(f"✅ {label} Step 1 WIN — {state.stats()}")
        return True

    # ── Step 2 (instant MTG) ────────────────────
    log.info(f"{'━'*52}")
    log.info(f"  {label} STEP 2 → INSTANT MTG ${mtg_amount} | {asset} {direction.upper()}")
    log.info(f"{'━'*52}")

    await asyncio.sleep(2)  # tiny buffer then retrade
    win = await place_one_trade(asset, direction, duration, mtg_amount)

    if win is None:
        log.warning(f"⚠️  {label} Step 2 result unknown/not placed — aborting this signal")
        return None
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
    async with trade_lock:
        state.stage = STAGE_TRADING

        won = await trade_signal_with_mtg(signal, "SIGNAL-3")

        if won is None:
            log.warning("⚠️  Signal 3 was not confirmed because of API/timeout issues → resetting safely")
            state.reset()
        elif won:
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
    async with trade_lock:
        state.stage = STAGE_TRADING

        won = await trade_signal_with_mtg(signal, "SIGNAL-4")

        if won is None:
            log.warning("⚠️  Signal 4 was not confirmed because of API/timeout issues")
        elif won:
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
        state.stage = STAGE_TRADING
        asyncio.create_task(handle_signal3(signal))

    elif state.stage == STAGE_SIGNAL4:
        state.stage = STAGE_TRADING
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
