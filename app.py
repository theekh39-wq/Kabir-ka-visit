from flask import Flask, jsonify, request
import aiohttp
import asyncio
import json
from byte import encrypt_api, Encrypt_ID
from visit_count_pb2 import Info

app = Flask(__name__)


def load_tokens(server_name):
    if server_name == "IND":
        path = "token_ind.json"
    elif server_name in {"BR", "US", "SAC", "NA"}:
        path = "token_br.json"
    else:
        path = "token_bd.json"

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        tokens = [
            item["token"]
            for item in data
            if isinstance(item, dict)
            and item.get("token")
            and item["token"] != "N/A"
        ]
        return tokens, len(tokens)

    except (OSError, json.JSONDecodeError, TypeError) as e:
        app.logger.error("Token load error: %s", e)
        return [], 0


def get_url(server_name):
    if server_name == "IND":
        return (
            "https://clientbp.freefireind.in/"
            "GetPlayerPersonalShow"
        )
    elif server_name in {"BR", "US", "SAC", "NA"}:
        return (
            "https://clientbp.freefireind.in/"
            "GetPlayerPersonalShow"
        )

    return (
        "https://clientbp.freefireind.in/"
        "GetPlayerPersonalShow"
    )


def parse_protobuf_response(response_data):
    try:
        info = Info()
        info.ParseFromString(response_data)

        account = info.AccountInfo

        return {
            "uid": account.UID or 0,
            "nickname": account.PlayerNickname or "",
            "likes": account.Likes or 0,
            "region": account.PlayerRegion or "",
            "level": account.Levels or 0,
        }

    except Exception as e:
        app.logger.error("Protobuf parsing error: %s", e)
        return None


async def visit(session, url, token, data):
    headers = {
        "ReleaseVersion": "OB56",
        "X-GA": "v1 1",
        "Authorization": f"Bearer {token}",
    }

    try:
        async with session.post(
            url,
            headers=headers,
            data=data,
            timeout=aiohttp.ClientTimeout(total=20),
        ) as resp:
            body = await resp.read()

            # HTTP success only; this does not independently
            # confirm that the in-game visit counter increased.
            return resp.status == 200, body, resp.status

    except (aiohttp.ClientError, asyncio.TimeoutError) as e:
        app.logger.warning("Request failed: %s", e)
        return False, None, None


async def process_accounts(tokens, uid, server_name):
    url = get_url(server_name)
    total_sent = 0
    total_success = 0
    total_failed = 0
    player_info = None

    encrypted = encrypt_api("08" + Encrypt_ID(str(uid)) + "1801")
    data = bytes.fromhex(encrypted)

    timeout = aiohttp.ClientTimeout(total=25)
    connector = aiohttp.TCPConnector(limit=20)

    async with aiohttp.ClientSession(
        connector=connector,
        timeout=timeout,
    ) as session:

        # Process each available token once; do not repeat tokens
        # to force the success count to reach a target.
        for start in range(0, len(tokens), 20):
            batch = tokens[start:start + 20]

            results = await asyncio.gather(
                *[
                    visit(session, url, token, data)
                    for token in batch
                ]
            )

            total_sent += len(batch)

            for success, body, status in results:
                if success:
                    total_success += 1

                    if player_info is None and body:
                        player_info = parse_protobuf_response(body)
                else:
                    total_failed += 1

            app.logger.info(
                "Sent=%s HTTP-success=%s Failed=%s",
                total_sent,
                total_success,
                total_failed,
            )

    return total_sent, total_success, total_failed, player_info


@app.route("/", methods=["GET"])
def home():
    return jsonify({
        "status": "online",
        "endpoint": "/visit",
        "required_parameters": ["uid", "server_name", "key"],
    })


@app.route("/visit", methods=["GET"])
def send_visits_query():
    uid = request.args.get("uid", "").strip()
    server_name = request.args.get("server_name", "").strip().upper()
    key = request.args.get("key", "")

    if not uid or not server_name or not key:
        return jsonify({
            "error": "Missing parameters: uid, server_name, key"
        }), 400

    if key != "DANNY":
        return jsonify({"error": "Invalid API key"}), 401

    try:
        uid_int = int(uid)
        if uid_int <= 0:
            raise ValueError
    except ValueError:
        return jsonify({"error": "uid must be a positive integer"}), 400

    if server_name not in {
        "IND", "BR", "US", "SAC", "NA",
        "BD", "ME", "PK", "TH", "VN", "ID"
    }:
        return jsonify({"error": "Unsupported server_name"}), 400

    tokens, token_count = load_tokens(server_name)

    if token_count == 0:
        return jsonify({
            "error": "No valid tokens found for server",
            "available_accounts": 0,
            "total_sent": 0,
            "total_success": 0,
            "total_failed": 0,
        }), 500

    try:
        total_sent, total_success, total_failed, player_info = (
            asyncio.run(
                process_accounts(tokens, uid_int, server_name)
            )
        )
    except Exception:
        app.logger.exception("Processing failed")
        return jsonify({
            "error": "Processing failed; check server logs",
            "available_accounts": token_count,
        }), 500

    response = {
        "available_accounts": token_count,
        "total_sent": total_sent,
        "total_success": total_success,
        "total_failed": total_failed,
        "count_type": "HTTP responses, not confirmed in-game visits",
    }

    if player_info:
        response.update(player_info)
    else:
        response["player_info"] = (
            "Could not decode player information"
        )

    return jsonify(response), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)

