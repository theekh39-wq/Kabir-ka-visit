from flask import Flask, request, jsonify
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
import json
import os
import requests
import urllib3

import uid_generator_pb2
import visit_count_pb2

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

app = Flask(__name__)

# OB56 protocol settings aligned with the supplied OB56 Like API source.
RELEASE_VERSION = "OB56"
APP_VERSION = "1.132.12"
USER_AGENT = "Dalvik/2.1.0 (Linux; U; Android 9; ASUS_Z01QD Build/PI)"
X_GA = "v1 1"
AES_KEY = b"4>!?DMF*4U+:T$.4"
AES_IV = b"tru1*eN!tIC.b}j~"

REGION_URLS = {
    "IND": "https://clientbp.freefireind.in/GetPlayerPersonalShow",
    "BD":  "https://clientbp.ppmainecoonghj.com/GetPlayerPersonalShow",
    "ID":  "https://clientbp.ppmainecoonghj.com/GetPlayerPersonalShow",
    "ME":  "https://clientbp.ppmainecoonghj.com/GetPlayerPersonalShow",
    "PK":  "https://clientbp.ppmainecoonghj.com/GetPlayerPersonalShow",
    "RU":  "https://clientbp.ppmainecoonghj.com/GetPlayerPersonalShow",
    "BR":  "https://client.us.freefiremobile.com/GetPlayerPersonalShow",
    "US":  "https://client.us.freefiremobile.com/GetPlayerPersonalShow",
    "SAC": "https://client.us.freefiremobile.com/GetPlayerPersonalShow",
    "NA":  "https://client.us.freefiremobile.com/GetPlayerPersonalShow",
}


def encrypt_message(plaintext: bytes) -> bytes:
    cipher = AES.new(AES_KEY, AES.MODE_CBC, AES_IV)
    return cipher.encrypt(pad(plaintext, AES.block_size))


def create_profile_payload(uid: str) -> bytes:
    message = uid_generator_pb2.uid_generator()
    message.krishna_ = int(uid)
    message.teamXdarks = 1
    return encrypt_message(message.SerializeToString())


def load_token(region: str):
    """Load a region token. OB56 tokens should be used in these files."""
    env_token = os.getenv("OB56_TOKEN", "").strip()
    if env_token:
        return env_token

    if region == "IND":
        filename = "token_ind.json"
    elif region == "BD":
        filename = "token_bd.json"
    elif region in {"BR", "US", "SAC", "NA"}:
        filename = "token_br.json"
    elif region == "ID":
        filename = "token_id.json"
    elif region == "RU":
        filename = "token_ru.json"
    else:
        filename = "token_ind.json"

    filepath = os.path.join(os.path.dirname(os.path.abspath(__file__)), filename)
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return None
    except (json.JSONDecodeError, OSError):
        return None

    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict) and item.get("token"):
                return str(item["token"])
            if isinstance(item, str) and item.strip():
                return item.strip()
    elif isinstance(data, dict):
        if data.get("token"):
            return str(data["token"])
        # Also accept { "tokens": [...] } format.
        tokens = data.get("tokens")
        if isinstance(tokens, list):
            for item in tokens:
                if isinstance(item, dict) and item.get("token"):
                    return str(item["token"])
                if isinstance(item, str) and item.strip():
                    return item.strip()
    return None


def fetch_profile(uid: str, region: str):
    token = load_token(region)
    if not token:
        return None, f"No OB56 token configured for region {region}."

    url = REGION_URLS.get(region)
    if not url:
        return None, "Unsupported region. Use IND, BD, ID, ME, PK, RU, BR, US, SAC or NA."

    payload = create_profile_payload(uid)
    headers = {
        "User-Agent": USER_AGENT,
        "Connection": "Keep-Alive",
        "Accept-Encoding": "gzip",
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/x-www-form-urlencoded",
        "X-GA": X_GA,
        "ReleaseVersion": RELEASE_VERSION,
    }

    try:
        response = requests.post(
            url,
            data=payload,
            headers=headers,
            verify=False,
            timeout=15,
        )
    except requests.RequestException as exc:
        return None, f"Request failed: {type(exc).__name__}: {exc}"

    if response.status_code != 200:
        return None, f"Game server returned HTTP {response.status_code}."

    try:
        info = visit_count_pb2.Info()
        info.ParseFromString(response.content)
        if not info.HasField("AccountInfo"):
            return None, "OB56 profile response did not contain AccountInfo."
        account = info.AccountInfo
    except Exception as exc:
        return None, f"Unable to decode OB56 profile response: {type(exc).__name__}: {exc}"

    # The extended parser reads OB55-known field numbers if OB56 still returns them.
    # If the OB56 response omits Level/Region, return N/A/requested region.
    level_value = int(account.Levels)
    level = level_value if level_value > 0 else None
    player_region = str(account.PlayerRegion).strip()

    return {
        "uid": str(account.UID),
        "nickname": str(account.PlayerNickname),
        "region": player_region or region,
        "level": level if level is not None else "N/A",
    }, None


@app.get("/health")
def health():
    return jsonify({
        "status": "ok",
        "version": RELEASE_VERSION,
        "app_version": APP_VERSION,
        "service": "info-api",
    })


@app.get("/info")
def info():
    uid = (request.args.get("uid") or request.args.get("UID") or "").strip()
    region = (request.args.get("region") or request.args.get("server_name") or "").strip().upper()

    if not uid or not uid.isdigit():
        return jsonify({"error": "Valid UID is required."}), 400
    if not region:
        return jsonify({"error": "Region is required. Example: IND"}), 400
    if region not in REGION_URLS:
        return jsonify({"error": "Unsupported region.", "region": region}), 400

    profile, error = fetch_profile(uid, region)
    if error:
        return jsonify({"error": error, "uid": uid, "region": region, "version": RELEASE_VERSION}), 502

    return jsonify(profile)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
