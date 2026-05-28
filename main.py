import requests
import time
import json
import os
import logging
from collections import deque

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S"
)
log = logging.getLogger(__name__)

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "8875833336:AAEYb9zevVJhkazIp26Gcv9kwsAdmF5whr4")
CHANNEL_ID     = os.getenv("CHANNEL_ID",     "-1003993029846")

POLL_INTERVAL  = 30
MAX_TOKEN_AGE  = 60
SEEN_MAX       = 10_000
SEEN_FILE      = "seen_tokens.json"
POST_DELAY     = 2   # seconds between each Telegram message

CHAIN_MAP = {
    'solana': 'SOLANA', 'ethereum': 'ETH', 'base': 'BASE', 'bsc': 'BNB',
    'ton': 'TON', 'sui': 'SUI', 'tron': 'TRON', 'arbitrum': 'ARB',
    'avalanche': 'AVAX', 'polygon': 'POLY'
}

DEXSCREENER_ENDPOINTS = [
    "https://api.dexscreener.com/token-profiles/latest/v1",
]

def load_seen_tokens():
    if os.path.exists(SEEN_FILE):
        try:
            with open(SEEN_FILE) as f:
                items = json.load(f)
            log.info(f"Loaded {len(items)} seen tokens from {SEEN_FILE}")
            return deque(items, maxlen=SEEN_MAX)
        except Exception as e:
            log.warning(f"Could not load {SEEN_FILE}: {e}")
    return deque(maxlen=SEEN_MAX)

def save_seen_tokens(seen):
    try:
        with open(SEEN_FILE, "w") as f:
            json.dump(list(seen), f)
    except Exception as e:
        log.warning(f"Could not save seen tokens: {e}")

def shorten_address(address):
    if len(address) > 12:
        return address[:8] + "..." + address[-4:]
    return address

def get_chain_name(chain_id):
    return CHAIN_MAP.get(str(chain_id).lower(), str(chain_id).upper())

def get_social_links(info):
    if not isinstance(info, dict):
        return {'telegram': None, 'twitter': None, 'discord': None, 'website': None}

    socials  = info.get('socials',  []) if isinstance(info.get('socials'),  list) else []
    websites = info.get('websites', []) if isinstance(info.get('websites'), list) else []

    links = {
        'telegram': None,
        'twitter':  None,
        'discord':  None,
        'website':  websites[0].get('url') if websites else None
    }

    for s in socials:
        if not isinstance(s, dict):
            continue
        s_type = (s.get('type') or s.get('platform', '')).lower()
        url    = s.get('url', '')
        if not url:
            continue
        if 'telegram' in s_type or 't.me' in url:
            links['telegram'] = url
        elif 'twitter' in s_type or 'x.com' in url or 'twitter.com' in url:
            links['twitter'] = url
        elif 'discord' in s_type:
            links['discord'] = url

    return links

def send_telegram_photo(caption, image_url):
    try:
        img_data = requests.get(image_url, timeout=10).content
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendPhoto"
        payload = {
            'chat_id':   CHANNEL_ID,
            'caption':   caption,
            'parse_mode': 'HTML',
        }
        r = requests.post(url, data=payload, files={'photo': img_data}, timeout=20)
        r.raise_for_status()
        return True
    except Exception as e:
        log.warning(f"Photo send failed: {e}")
        return False

def send_telegram_text(text):
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        payload = {
            'chat_id':    CHANNEL_ID,
            'text':       text,
            'parse_mode': 'HTML',
        }
        r = requests.post(url, json=payload, timeout=10)
        r.raise_for_status()
        return True
    except Exception as e:
        log.warning(f"Text send failed: {e}")
        return False

def build_message(token_data):
    base      = token_data.get('baseToken') or {}
    name      = base.get('name',    'Unknown')
    symbol    = base.get('symbol',  '')
    address   = base.get('address', '')
    chain_id  = token_data.get('chainId', 'solana')
    pair_addr = token_data.get('pairAddress', address)

    chain_name      = get_chain_name(chain_id)
    short_ca        = shorten_address(address)
    dexscreener_url = f"https://dexscreener.com/{chain_id}/{pair_addr}"

    info    = token_data.get('info') or {}
    socials = get_social_links(info)

    msg  = f"🔔 <b>NEW TOKEN: {name} ({symbol}) — {short_ca}</b>\n"
    msg += f"⛓️ Chain: <b>{chain_name}</b>\n\n"

    if socials['telegram']:
        msg += f"📱 Telegram: <a href='{socials['telegram']}'>Join Group</a>\n"
    if socials['twitter']:
        msg += f"🐦 X/Twitter: <a href='{socials['twitter']}'>Follow</a>\n"
    if socials['discord']:
        msg += f"💬 Discord: <a href='{socials['discord']}'>Join</a>\n"
    if socials['website']:
        msg += f"🌐 Website: <a href='{socials['website']}'>Visit</a>\n"

    msg += f"\n📝 <b>Contract:</b>\n<code>{address}</code>\n"
    msg += f"\n📊 <a href='{dexscreener_url}'>View Chart on DEXScreener</a>\n"
    msg += "\nLong-term investment project 🚀\nPowered by @felinettracker"

    return msg.strip()

def post_token(token_data):
    name     = (token_data.get('baseToken') or {}).get('name', 'Unknown')
    chain    = get_chain_name(token_data.get('chainId', '?'))
    message  = build_message(token_data)
    image_url = (token_data.get('info') or {}).get('imageUrl')

    if image_url and send_telegram_photo(message, image_url):
        log.info(f"✅ Posted with image → {name} ({chain})")
    elif send_telegram_text(message):
        log.info(f"✅ Posted as text  → {name} ({chain})")
    else:
        log.error(f"❌ Failed to post  → {name} ({chain})")

    time.sleep(POST_DELAY)  # avoid Telegram rate limit

def fetch_pairs_from_endpoint(url):
    try:
        r = requests.get(url, timeout=15)
        r.raise_for_status()
        data = r.json()
    except Exception as e:
        log.warning(f"Fetch error ({url}): {e}")
        return []

    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        return data.get('pairs', [])
    return []

def normalize_pair(item):
    if not isinstance(item, dict):
        return None

    if 'tokenAddress' in item and 'baseToken' not in item:
        address = item.get('tokenAddress', '')
        if not address:
            return None
        return {
            'baseToken':     {'address': address, 'name': item.get('description', address)[:40], 'symbol': ''},
            'chainId':       item.get('chainId', 'unknown'),
            'pairAddress':   address,
            'pairCreatedAt': 0,
            'info': {
                'imageUrl': item.get('icon'),
                'websites': [{'url': item['links'][0]['url']}] if item.get('links') else [],
                'socials':  [
                    {'type': l.get('type', l.get('label', '')), 'url': l.get('url', '')}
                    for l in item.get('links', [])
                    if isinstance(l, dict) and l.get('url')
                ]
            }
        }

    return item

def get_new_pairs(seen):
    now_ms    = time.time() * 1000
    new_count = 0

    for endpoint in DEXSCREENER_ENDPOINTS:
        raw_items = fetch_pairs_from_endpoint(endpoint)

        for raw in raw_items:
            pair = normalize_pair(raw)
            if not pair:
                continue

            address = (pair.get('baseToken') or {}).get('address')
            if not address or address in seen:
                continue

            created_at  = pair.get('pairCreatedAt', 0) or 0
            age_minutes = (now_ms - created_at) / 60_000 if created_at else 0

            if created_at == 0 or age_minutes < MAX_TOKEN_AGE:
                seen.append(address)
                post_token(pair)
                new_count += 1

    return new_count

def main():
    log.info("🚀 Felinet Multi-Chain Token Tracker started!")
    log.info(f"   Polling every {POLL_INTERVAL}s | Max token age: {MAX_TOKEN_AGE}min")

    seen = load_seen_tokens()

    try:
        while True:
            count = get_new_pairs(seen)
            log.info(f"Scanned → {count} new token(s) posted")
            save_seen_tokens(seen)
            time.sleep(POLL_INTERVAL)

    except KeyboardInterrupt:
        log.info("🛑 Stopped by user.")
        save_seen_tokens(seen)

if __name__ == "__main__":
    main()
