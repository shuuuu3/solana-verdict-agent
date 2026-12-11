"""Solana JSON-RPC client (stdlib only, public endpoints, no key).

Used as an independent on-chain cross-check against CoinGecko's onchain
data: token supply, mint/freeze authority decoded from the mint account,
and largest accounts when the public endpoint allows it. Rate limits on
public RPCs are common; every method returns (value, None) or
(None, error_string) and a failure is reported as unavailable, never as
a zero.
"""
import base64
import json
import time
import urllib.request
import urllib.error

RPC_URLS = [
    "https://api.mainnet-beta.solana.com",
    "https://solana-rpc.publicnode.com",
]


def _rpc(url, method, params, timeout=30):
    body = json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    ).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={
        "Content-Type": "application/json",
        "User-Agent": "solana-verdict-agent/0.1",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8")), None
    except urllib.error.HTTPError as e:
        return None, "solana rpc HTTP %s" % e.code
    except Exception as e:
        return None, "solana rpc failed: %s" % e


def _call(method, params, retries=2):
    """Try each endpoint, retrying once on 429/transport errors."""
    last_err = None
    for url in RPC_URLS:
        for attempt in range(retries + 1):
            data, err = _rpc(url, method, params)
            if err:
                last_err = err
                time.sleep(0.5 * (attempt + 1))
                continue
            if isinstance(data, dict) and "error" in data:
                last_err = "solana rpc error: %s" % data["error"].get("message")
                time.sleep(0.5 * (attempt + 1))
                continue
            return data.get("result"), None
        # next endpoint
    return None, last_err or "solana rpc unavailable"


def get_token_supply(mint):
    result, err = _call("getTokenSupply", [mint])
    if err:
        return None, err
    value = (result or {}).get("value") or {}
    if "uiAmount" not in value:
        return None, "solana rpc: no supply in response"
    return value, None


def decode_mint_account(data_b64):
    """Decode an SPL Token mint account.

    Layout: mint_authority_option u32, mint_authority [32], supply u64,
    decimals u8, is_initialized u8, freeze_authority_option u32,
    freeze_authority [32]. Returns dict or None on bad data.
    """
    try:
        raw = base64.b64decode(data_b64)
    except Exception:
        return None
    if len(raw) < 82:
        return None
    mint_opt = int.from_bytes(raw[0:4], "little")
    freeze_opt = int.from_bytes(raw[46:50], "little")
    return {
        "mint_authority": raw[4:36].hex() if mint_opt == 1 else None,
        "mint_authority_renounced": mint_opt == 0,
        "freeze_authority": raw[50:82].hex() if freeze_opt == 1 else None,
        "freeze_authority_renounced": freeze_opt == 0,
        "supply_raw": int.from_bytes(raw[36:44], "little"),
        "decimals": raw[44],
        "is_initialized": raw[45] == 1,
    }


def get_mint_authorities(mint):
    result, err = _call("getAccountInfo", [mint, {"encoding": "base64"}])
    if err:
        return None, err
    value = (result or {}).get("value")
    if not value or not value.get("data"):
        return None, "solana rpc: mint account not found"
    decoded = decode_mint_account(value["data"][0])
    if decoded is None:
        return None, "solana rpc: could not decode mint account"
    return decoded, None


def get_largest_accounts(mint):
    result, err = _call("getTokenLargestAccounts", [mint])
    if err:
        return None, err
    value = (result or {}).get("value") or []
    if not value:
        return None, "solana rpc: no largest accounts in response"
    return value, None
