import json
import os
import time
from pathlib import Path
from datetime import datetime, timezone

import requests

DEX = "https://api.dexscreener.com"
RUG = "https://api.rugcheck.xyz"
STATE_FILE = Path("scan_state.json")
BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

# Aggressive discovery, but still requires meaningful liquidity and activity.
MIN_LIQUIDITY_USD = float(os.getenv("MIN_LIQUIDITY_USD", "8000"))
MIN_VOLUME_1H_USD = float(os.getenv("MIN_VOLUME_1H_USD", "2000"))
MIN_VOLUME_24H_USD = float(os.getenv("MIN_VOLUME_24H_USD", "15000"))
MIN_TXNS_1H = int(os.getenv("MIN_TXNS_1H", "20"))
MAX_PAIR_AGE_HOURS = float(os.getenv("MAX_PAIR_AGE_HOURS", "24"))
MAX_RUGCHECK_SCORE = int(os.getenv("MAX_RUGCHECK_SCORE", "40"))
MAX_TOKENS_PER_RUN = int(os.getenv("MAX_TOKENS_PER_RUN", "30"))

session = requests.Session()
session.headers.update({"User-Agent": "SolanaMemeScanner/1.0", "Accept": "application/json"})

def get_json(url, timeout=15):
    response = session.get(url, timeout=timeout)
    response.raise_for_status()
    return response.json()

def send_telegram(message):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    response = session.post(url, json={
        "chat_id": CHAT_ID,
        "text": message,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }, timeout=20)
    response.raise_for_status()

def load_state():
    try:
        data = json.loads(STATE_FILE.read_text())
        return set(data.get("alerted_mints", []))
    except (OSError, json.JSONDecodeError):
        return set()

def save_state(alerted):
    # Keep only the newest 5,000 addresses.
    STATE_FILE.write_text(json.dumps({
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "alerted_mints": list(alerted)[-5000:]
    }, indent=2))

def number(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default

def rugcheck(mint):
    # Cached public summary endpoint; no wallet or API key is needed for this basic check.
    return get_json(f"{RUG}/v1/tokens/{mint}/report/summary", timeout=18)

def assess_pair(pair):
    liquidity = number((pair.get("liquidity") or {}).get("usd"))
    volume = pair.get("volume") or {}
    txns = pair.get("txns") or {}
    h1 = txns.get("h1") or {}
    h24 = txns.get("h24") or {}
    vol1 = number(volume.get("h1"))
    vol24 = number(volume.get("h24"))
    buys1 = int(number(h1.get("buys")))
    sells1 = int(number(h1.get("sells")))
    total1 = buys1 + sells1

    created = number(pair.get("pairCreatedAt"))
    age_hours = (time.time() * 1000 - created) / 3600000 if created else 999999
    price_change = number((pair.get("priceChange") or {}).get("h1"), -999)

    reasons = []
    if liquidity < MIN_LIQUIDITY_USD: reasons.append("liquidity too low")
    if vol1 < MIN_VOLUME_1H_USD: reasons.append("1h volume too low")
    if vol24 < MIN_VOLUME_24H_USD: reasons.append("24h volume too low")
    if total1 < MIN_TXNS_1H: reasons.append("not enough 1h transactions")
    if age_hours > MAX_PAIR_AGE_HOURS or age_hours < 0: reasons.append("pair outside age window")
    if total1 and buys1 < sells1: reasons.append("sells exceed buys")
    if price_change < -10: reasons.append("1h price momentum too weak")
    return not reasons, {
        "liquidity": liquidity, "vol1": vol1, "vol24": vol24,
        "buys1": buys1, "sells1": sells1, "age_hours": age_hours,
        "price_change": price_change, "reasons": reasons
    }

def main():
    alerted = load_state()
    profiles = get_json(f"{DEX}/token-profiles/latest/v1")
    candidates = []
    seen = set()

    for item in profiles if isinstance(profiles, list) else []:
        if item.get("chainId") != "solana":
            continue
        mint = item.get("tokenAddress")
        if mint and mint not in alerted and mint not in seen:
            seen.add(mint)
            candidates.append(mint)
        if len(candidates) >= MAX_TOKENS_PER_RUN:
            break

    print(f"Checking {len(candidates)} new Solana profile tokens")
    new_alerts = 0

    for mint in candidates:
        try:
            pairs = get_json(f"{DEX}/token-pairs/v1/solana/{mint}")
            if not isinstance(pairs, list) or not pairs:
                continue
            sol_pairs = [p for p in pairs if p.get("chainId") == "solana"]
            if not sol_pairs:
                continue
            pair = max(sol_pairs, key=lambda p: number((p.get("liquidity") or {}).get("usd")))
            passed, stats = assess_pair(pair)
            if not passed:
                print(f"SKIP {mint}: {', '.join(stats['reasons'])}")
                continue

            # Fail closed: no buy alert if RugCheck is unavailable or score is missing/high.
            report = rugcheck(mint)
            score = report.get("score_normalised")
            if score is None:
                print(f"SKIP {mint}: RugCheck score unavailable")
                continue
            score = int(number(score, 999))
            risks = report.get("risks") or []
            severe = [
                r for r in risks
                if str(r.get("level", "")).lower() in ("danger", "critical", "high")
            ]
            if score > MAX_RUGCHECK_SCORE or severe:
                print(f"SKIP {mint}: RugCheck risk score={score}, severe={len(severe)}")
                continue

            token = pair.get("baseToken") or {}
            symbol = str(token.get("symbol", "UNKNOWN"))[:20]
            name = str(token.get("name", "Unknown token"))[:40]
            price = pair.get("priceUsd") or "unknown"
            pair_url = pair.get("url") or f"https://dexscreener.com/solana/{mint}"
            age = stats["age_hours"]
            message = (
                "🚨 <b>SOLANA EARLY-MEME SIGNAL</b> 🚨\n\n"
                f"<b>{name} (${symbol})</b>\n"
                f"Price: ${price}\n"
                f"Liquidity: ${stats['liquidity']:,.0f}\n"
                f"Volume 1h: ${stats['vol1']:,.0f} | 24h: ${stats['vol24']:,.0f}\n"
                f"1h buys/sells: {stats['buys1']}/{stats['sells1']}\n"
                f"Pair age: {age:.1f} hours\n"
                f"1h price change: {stats['price_change']:.1f}%\n"
                f"RugCheck normalized score: {score}\n\n"
                f"<a href=\"{pair_url}\">Open DexScreener</a>\n"
                f"<code>{mint}</code>\n\n"
                "⚠️ Research signal only. Verify token, holders, liquidity and sellability yourself. No trade is placed."
            )
            send_telegram(message)
            alerted.add(mint)
            new_alerts += 1
            print(f"ALERT sent for {symbol} {mint}")
            time.sleep(1.2)  # Be gentle with public APIs.
        except requests.RequestException as exc:
            print(f"API error for {mint}: {exc}")
        except Exception as exc:
            print(f"Unexpected error for {mint}: {exc}")

    save_state(alerted)
    print(f"Finished. New alerts: {new_alerts}")

if __name__ == "__main__":
    main()
