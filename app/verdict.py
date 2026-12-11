"""Verdict engine: turn CoinGecko onchain data + Solana RPC cross-checks
into a one-page verdict sheet.

Rules are fixed and explainable; every figure on the sheet carries its
source. Missing data is reported as unavailable, never filled in as zero.
Thresholds live here so a judge can read them in one place.
"""
import math
import re
import time

BASE58 = set("123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz")

# --- thresholds (see README for the reasoning) ---
VOL_STRONG = 0.05   # 24h volume / market cap
VOL_OK = 0.01
LIQ_DEEP = 0.02     # top-pool reserve / market cap
LIQ_OK = 0.005
TOP10_SPREAD = 0.25
TOP10_CONCENTRATED = 0.45


def _f(x):
    try:
        if x is None:
            return None
        v = float(x)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def _pct(x):
    return None if x is None else x * 100.0


def _band(value, strong, ok, higher_is_better=True):
    """Return ('strong'|'ok'|'thin'|None, label)."""
    if value is None:
        return None, "unavailable"
    if higher_is_better:
        if value >= strong:
            return "strong", "strong"
        if value >= ok:
            return "ok", "ok"
        return "thin", "thin"
    if value <= strong:
        return "strong", "strong"
    if value <= ok:
        return "ok", "ok"
    return "thin", "thin"


def valid_mint(mint):
    return (
        isinstance(mint, str)
        and 32 <= len(mint) <= 44
        and all(c in BASE58 for c in mint)
    )


def build_verdict(mint, cg, sol, fetched_at=None):
    """cg: dict of CoinGecko payloads, sol: dict of Solana RPC results.

    Returns the verdict sheet dict (JSON-serialisable).
    """
    fetched_at = fetched_at or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    errors = []
    checks = []
    sheet = {
        "mint": mint,
        "fetched_at": fetched_at,
        "sources": {
            "coingecko": "https://pro-api.coingecko.com/api/v3 "
                         "(onchain: token, pools, info, top_holders)",
            "solana_rpc": "https://api.mainnet-beta.solana.com "
                          "(getTokenSupply, getAccountInfo)",
            "explorer": "https://solscan.io/token/%s" % mint,
        },
        "errors": errors,
        "checks": checks,
    }

    token = (cg.get("token") or {}).get("data", {}).get("attributes") or {}
    if not token:
        errors.append("coingecko token lookup failed: %s"
                      % (cg.get("token_error") or "no data"))
        sheet["verdict"] = "INSUFFICIENT DATA"
        sheet["summary"] = ("CoinGecko has no onchain record for this mint. "
                            "Nothing can be judged from data that does not exist.")
        return sheet
    sheet["token"] = {
        "name": token.get("name"),
        "symbol": token.get("symbol"),
        "decimals": token.get("decimals"),
        "image_url": token.get("image_url"),
        "coingecko_coin_id": token.get("coingecko_coin_id"),
        "geckoterminal_url":
            "https://www.geckoterminal.com/solana/tokens/%s" % mint,
    }
    price = _f(token.get("price_usd"))
    mcap = _f(token.get("market_cap_usd")) or _f(token.get("fdv_usd"))
    fdv = _f(token.get("fdv_usd"))
    vol24 = _f((token.get("volume_usd") or {}).get("h24"))
    reserve = _f(token.get("total_reserve_in_usd"))
    supply_cg = _f(token.get("normalized_total_supply"))
    sheet["market"] = {
        "price_usd": price, "market_cap_usd": mcap, "fdv_usd": fdv,
        "volume_24h_usd": vol24, "total_reserve_usd": reserve,
        "supply_coingecko": supply_cg,
    }

    pools = (cg.get("pools") or {}).get("data") or []
    if not pools:
        errors.append("coingecko pools lookup failed: %s"
                      % (cg.get("pools_error") or "no data"))
    # The pools endpoint does not order by liquidity: pick the pool with
    # the largest reserve, so a dust pool never stands in for the market.
    def _reserve(p):
        return _f((p.get("attributes") or {}).get("reserve_in_usd")) or 0.0
    pools_sorted = sorted(pools, key=_reserve, reverse=True)
    top_pool = (pools_sorted[0].get("attributes") or {}) if pools_sorted else {}
    sheet["pools_seen"] = len(pools)
    pool_chg = (top_pool.get("price_change_percentage") or {})
    pool_txns = (top_pool.get("transactions") or {}).get("h24") or {}
    sheet["top_pool"] = {
        "address": top_pool.get("address"),
        "name": top_pool.get("name"),
        "reserve_usd": _f(top_pool.get("reserve_in_usd")),
        "volume_24h_usd": _f((top_pool.get("volume_usd") or {}).get("h24")),
        "price_change_24h_pct": _f(pool_chg.get("h24")),
        "price_change_7d_pct": None,
        "txns_24h": {
            "buys": pool_txns.get("buys"), "sells": pool_txns.get("sells"),
            "buyers": pool_txns.get("buyers"),
            "sellers": pool_txns.get("sellers"),
            "unique_traders": pool_txns.get("unique_traders"),
        },
    }

    chart = (cg.get("chart7d") or {}).get("prices") or []
    if len(chart) >= 2:
        first, last = chart[0][1], chart[-1][1]
        if first:
            sheet["top_pool"]["price_change_7d_pct"] = (last - first) / first * 100

    info = (cg.get("info") or {}).get("data", {}).get("attributes") or {}
    holders_dist = (info.get("holders") or {}).get("distribution_percentage") or {}
    top10 = _f(holders_dist.get("top_10"))
    if top10 is not None:
        top10 /= 100.0
    holders_count = (info.get("holders") or {}).get("count")
    sheet["holders"] = {
        "count": holders_count,
        "top10_share": top10,
        "top10_share_source": "coingecko token info (holders.distribution_percentage)",
    }
    sheet["security"] = {
        "mint_authority": info.get("mint_authority"),
        "freeze_authority": info.get("freeze_authority"),
        "is_honeypot": info.get("is_honeypot"),
        "gt_score": _f(info.get("gt_score")),
        "gt_verified": info.get("gt_verified"),
        "developer_holding_pct": _f(info.get("developer_holding_percentage")),
    }

    # --- Solana RPC cross-checks ---
    supply_sol = (sol.get("supply") or {}).get("uiAmount")
    sheet["solana_crosscheck"] = {
        "supply_rpc": _f(supply_sol),
        "supply_match": None,
        "mint_authority_rpc": None,
        "freeze_authority_rpc": None,
        "mint_authority_agrees": None,
    }
    if supply_sol is not None and supply_cg:
        sheet["solana_crosscheck"]["supply_match"] = (
            abs(float(supply_sol) - supply_cg) / max(supply_cg, 1e-12) < 0.01)
    mint_acct = sol.get("mint_account")
    if mint_acct:
        sheet["solana_crosscheck"]["mint_authority_rpc"] = (
            "renounced" if mint_acct.get("mint_authority_renounced")
            else "live")
        sheet["solana_crosscheck"]["freeze_authority_rpc"] = (
            "renounced" if mint_acct.get("freeze_authority_renounced")
            else "live")
        cg_mint = (info.get("mint_authority") or "").lower()
        if cg_mint in ("no", "renounced"):
            sheet["solana_crosscheck"]["mint_authority_agrees"] = bool(
                mint_acct.get("mint_authority_renounced"))
        elif cg_mint in ("yes", "live"):
            sheet["solana_crosscheck"]["mint_authority_agrees"] = bool(
                not mint_acct.get("mint_authority_renounced"))
    if sol.get("supply_error"):
        errors.append("solana getTokenSupply unavailable: %s"
                      % sol["supply_error"])
    if sol.get("mint_account_error"):
        errors.append("solana getAccountInfo unavailable: %s"
                      % sol["mint_account_error"])

    # --- scored checks ---
    # Stablecoins hold $1 by design, so a turnover ratio says nothing
    # about backing for them; the check is marked not-applicable instead
    # of being scored. Detection: price near $1 and a flat 7-day move.
    chg7d = sheet["top_pool"]["price_change_7d_pct"]
    is_stable = (
        price is not None and 0.98 <= price <= 1.02
        and chg7d is not None and abs(chg7d) <= 2.0)
    denom = mcap or fdv
    vol_ratio = (vol24 / denom) if (vol24 is not None and denom) else None
    liq_ratio = None
    top_reserve = sheet["top_pool"]["reserve_usd"]
    if top_reserve is not None and denom:
        liq_ratio = top_reserve / denom

    if is_stable:
        checks.append({
            "id": "volume_backing", "label": "Volume backing",
            "value": vol_ratio, "value_pct": _pct(vol_ratio),
            "level": None,
            "detail": ("stablecoin (price ~$1): turnover ratio not "
                       "comparable, check not scored"),
        })
    else:
        level, _ = _band(vol_ratio, VOL_STRONG, VOL_OK)
        checks.append({
            "id": "volume_backing", "label": "Volume backing",
            "value": vol_ratio, "value_pct": _pct(vol_ratio),
            "level": level,
            "detail": ("24h volume is %s of market cap"
                       % ("%.2f%%" % _pct(vol_ratio) if vol_ratio is not None
                          else "unknown")),
        })
    level, _ = _band(liq_ratio, LIQ_DEEP, LIQ_OK)
    checks.append({
        "id": "liquidity_depth", "label": "Liquidity depth",
        "value": liq_ratio, "value_pct": _pct(liq_ratio),
        "level": level,
        "detail": ("Top pool holds %s of market cap in reserve"
                   % ("%.2f%%" % _pct(liq_ratio) if liq_ratio is not None
                      else "unknown")),
    })
    level, _ = _band(top10, TOP10_SPREAD, TOP10_CONCENTRATED,
                     higher_is_better=False)
    checks.append({
        "id": "holder_spread", "label": "Holder spread",
        "value": top10, "value_pct": _pct(top10),
        "level": level,
        "detail": ("Top 10 holders own %s of supply"
                   % ("%.1f%%" % _pct(top10) if top10 is not None
                      else "unknown")),
    })
    traders = sheet["top_pool"]["txns_24h"]["unique_traders"]
    buys = sheet["top_pool"]["txns_24h"]["buys"]
    sells = sheet["top_pool"]["txns_24h"]["sells"]
    level = None
    if traders is not None:
        level = "strong" if traders >= 1000 else ("ok" if traders >= 100
                                                   else "thin")
    checks.append({
        "id": "trader_breadth", "label": "Trader breadth",
        "value": traders, "value_pct": None,
        "level": level,
        "detail": ("%s unique traders in 24h (%s buys / %s sells)"
                   % (traders if traders is not None else "?",
                      buys if buys is not None else "?",
                      sells if sells is not None else "?")),
    })
    sec = sheet["security"]
    # A live mint/freeze authority is a flag, not an automatic fail:
    # regulated stablecoins and managed tokens keep them by design.
    # Only a honeypot flag fails the check outright.
    sec_level = "strong"
    sec_notes = []
    if sec["mint_authority"] in ("yes", "live"):
        sec_level = "ok"
        sec_notes.append("mint authority still live")
    if sec["freeze_authority"] in ("yes", "live"):
        sec_level = "ok"
        sec_notes.append("freeze authority still live")
    if sec["is_honeypot"] is True:
        sec_level = "thin"
        sec_notes.append("flagged as honeypot")
    if sec["mint_authority"] is None and sec["freeze_authority"] is None \
            and sec["is_honeypot"] is None:
        sec_level = None
        sec_notes.append("no security data reported")
    checks.append({
        "id": "security", "label": "Security flags",
        "value": sec["gt_score"], "value_pct": None,
        "level": sec_level,
        "detail": ("; ".join(sec_notes)
                   if sec_notes else "mint renounced, freeze renounced, "
                   "no honeypot flag (GT score %s)"
                   % (round(sec["gt_score"], 1)
                      if sec["gt_score"] is not None else "?")),
    })

    # --- verdict ---
    levels = [c["level"] for c in checks]
    measured = [l for l in levels if l is not None]
    if not measured or vol_ratio is None:
        verdict = "INSUFFICIENT DATA"
    elif "thin" in measured:
        verdict = "THIN"
    elif all(l == "strong" for l in measured):
        verdict = "BACKED"
    else:
        verdict = "MIXED"
    sheet["verdict"] = verdict
    chg24 = sheet["top_pool"]["price_change_24h_pct"]
    move = ("up %.1f%% in 24h" % chg24 if chg24 is not None and chg24 > 0
            else "down %.1f%% in 24h" % abs(chg24)
            if chg24 is not None and chg24 < 0
            else "flat in 24h" if chg24 is not None else "move unknown")
    name = sheet["token"]["symbol"] or sheet["token"]["name"] or mint[:8]
    if verdict == "BACKED":
        sheet["summary"] = (
            "%s is %s, and the move is backed: volume, liquidity, holders "
            "and security all clear." % (name, move))
    elif verdict == "THIN":
        thin = [c["label"] for c in checks if c["level"] == "thin"]
        sheet["summary"] = (
            "%s is %s, but the backing is thin: %s."
            % (name, move, ", ".join(thin)))
    elif verdict == "MIXED":
        sheet["summary"] = (
            "%s is %s. Some backing is there, some is not — see the checks."
            % (name, move))
    else:
        sheet["summary"] = ("Not enough data to judge %s. %s"
                            % (name, "; ".join(errors) if errors
                               else "core figures are missing."))
    return sheet
