"""CLI: python3 cli.py <solana-mint-address> [--json]

Prints a one-page verdict sheet (Markdown) or the raw JSON sheet.
Reads COINGECKO_API_KEY from the environment (or a .env file next to it).
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.coingecko import CoinGeckoClient
from app.solana import get_token_supply, get_mint_authorities
from app.verdict import build_verdict, valid_mint


def load_dotenv():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if os.path.exists(path):
        for line in open(path):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


def fetch(mint):
    cg_client = CoinGeckoClient()
    cg, sol = {}, {}
    token, err = cg_client.onchain_token(mint)
    cg["token"], cg["token_error"] = token, err
    pools, err = cg_client.onchain_pools(mint)
    cg["pools"], cg["pools_error"] = pools, err
    info, err = cg_client.onchain_token_info(mint)
    cg["info"], cg["info_error"] = info, err
    coin_id = ((info or {}).get("data", {}).get("attributes") or {}
               ).get("coingecko_coin_id")
    if coin_id:
        chart, err = cg_client.market_chart_7d(coin_id)
        cg["chart7d"], cg["chart7d_error"] = chart, err
    supply, err = get_token_supply(mint)
    sol["supply"], sol["supply_error"] = supply, err
    mint_acct, err = get_mint_authorities(mint)
    sol["mint_account"], sol["mint_account_error"] = mint_acct, err
    return cg, sol, cg_client.calls


def render_markdown(sheet):
    lines = []
    lines.append("# Verdict: %s (%s)" % (
        sheet["token"].get("symbol") or sheet["token"].get("name") or "?",
        sheet["mint"]))
    lines.append("")
    lines.append("**%s** — %s" % (sheet["verdict"], sheet["summary"]))
    lines.append("")
    m = sheet["market"]
    lines.append("## Market (CoinGecko onchain)")
    lines.append("- Price: $%s" % (m["price_usd"] if m["price_usd"] is not None
                                   else "n/a"))
    lines.append("- Market cap: $%s" % (
        "{:,.0f}".format(m["market_cap_usd"])
        if m["market_cap_usd"] else "n/a"))
    lines.append("- 24h volume: $%s" % (
        "{:,.0f}".format(m["volume_24h_usd"])
        if m["volume_24h_usd"] else "n/a"))
    lines.append("- 24h change: %s%%" % (
        round(sheet["top_pool"]["price_change_24h_pct"], 2)
        if sheet["top_pool"]["price_change_24h_pct"] is not None else "n/a"))
    lines.append("- 7d change: %s%%" % (
        round(sheet["top_pool"]["price_change_7d_pct"], 2)
        if sheet["top_pool"]["price_change_7d_pct"] is not None else "n/a"))
    lines.append("")
    lines.append("## Checks")
    for c in sheet["checks"]:
        lines.append("- [%s] %s — %s" % (
            (c["level"] or "?").upper(), c["label"], c["detail"]))
    lines.append("")
    lines.append("## Solana cross-check")
    x = sheet["solana_crosscheck"]
    lines.append("- Supply (RPC): %s" % (x["supply_rpc"]
                                          if x["supply_rpc"] is not None
                                          else "unavailable"))
    lines.append("- Supply matches CoinGecko: %s" % x["supply_match"])
    lines.append("- Mint authority (RPC): %s" % x["mint_authority_rpc"])
    lines.append("- Freeze authority (RPC): %s" % x["freeze_authority_rpc"])
    lines.append("- Mint authority agrees with CoinGecko: %s"
                 % x["mint_authority_agrees"])
    if sheet["errors"]:
        lines.append("")
        lines.append("## Gaps")
        for e in sheet["errors"]:
            lines.append("- %s" % e)
    lines.append("")
    lines.append("Fetched at %s. Data: CoinGecko API. "
                 "Explorer: %s" % (sheet["fetched_at"],
                                   sheet["sources"]["explorer"]))
    return "\n".join(lines)


def main(argv):
    load_dotenv()
    if len(argv) < 2 or not valid_mint(argv[1]):
        print("usage: python3 cli.py <solana-mint-address> [--json]")
        return 2
    mint = argv[1]
    if not os.environ.get("COINGECKO_API_KEY"):
        print("COINGECKO_API_KEY is not set (see .env.example).")
        return 2
    cg, sol, calls = fetch(mint)
    sheet = build_verdict(mint, cg, sol)
    sheet["coingecko_calls"] = calls
    if "--json" in argv:
        print(json.dumps(sheet, indent=2))
    else:
        print(render_markdown(sheet))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
