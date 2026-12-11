# Solana Verdict Agent

**Is this Solana token's move backed — or just noise?**

Paste a Solana mint address. The agent pulls CoinGecko onchain data and
Solana RPC data, then returns a one-page verdict sheet:

- **Volume backing** — 24h volume as a share of market cap
- **Liquidity depth** — top-pool reserve as a share of market cap
- **Holder spread** — top-10 holder share and holder count
- **Trader breadth** — unique traders, buys vs sells in 24h
- **Security flags** — mint/freeze authority, honeypot flag, GT score
- **Solana cross-check** — token supply and mint authority read directly
  from Solana RPC and compared with CoinGecko's figures

Verdicts are **BACKED / MIXED / THIN / INSUFFICIENT DATA**. Every figure
links to its source. Missing data is shown as unavailable, never filled in
as zero. No trading advice, no price predictions.

Built for the [Superteam × CoinGecko Long Tail hackathon](https://superteam.fun/earn/listing/long-tail-ai-agents-with-coingecko-data/)
(AI Agents track). Submission deadline: 2026-12-15 23:59 UTC.

## Run it

```bash
cp .env.example .env   # put your CoinGecko Pro API key in COINGECKO_API_KEY
python3 cli.py DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263   # BONK
python3 server.py      # web UI on http://localhost:8000
```

Python 3.10+ with the standard library only — no dependencies to install.
`GET /api/verdict?token=<mint>` returns the sheet as JSON.

## How CoinGecko API is used

All market data comes from the CoinGecko Pro API (`pro-api.coingecko.com`),
Analyst plan. The agent calls, per token:

| Endpoint | What it feeds |
| --- | --- |
| `GET /onchain/networks/solana/tokens/{mint}` | price, market cap / FDV, 24h volume, total reserve, supply |
| `GET /onchain/networks/solana/tokens/{mint}/pools` | top pool, its reserve, 24h volume, price change, 24h trades |
| `GET /onchain/networks/solana/tokens/{mint}/info` | mint/freeze authority, honeypot flag, GT score, holder distribution, developer holding |
| `GET /onchain/networks/solana/tokens/{mint}/top_holders` | holder concentration (cross-check for the info endpoint) |
| `GET /coins/{id}/market_chart?days=7` | 7-day price change (only when the token has a CoinGecko coin id) |

The verdict thresholds are fixed and listed in `app/verdict.py`:
volume/market-cap ≥ 5% is strong, 1–5% ok, below 1% thin; top-pool
reserve/market-cap ≥ 2% deep, 0.5–2% ok, below 0.5% thin; top-10 holder
share ≤ 25% spread, 25–45% mixed, above 45% concentrated. A token is
BACKED only when every measured check clears; any thin check makes it
THIN. Data is attributed wherever it is shown, per the
[CoinGecko attribution guide](https://brand.coingecko.com/).

## How Solana is used

Solana is not just the token's home chain — it is the independent check on
CoinGecko's numbers, read live from Solana JSON-RPC (public endpoints, no
key):

- `getTokenSupply` — supply is compared with CoinGecko's normalized supply
  (within 1% counts as a match).
- `getAccountInfo` on the mint — the SPL Token mint account is decoded
  (mint authority, freeze authority, supply, decimals) and compared with
  CoinGecko's `mint_authority` / `freeze_authority` fields.
- `getTokenLargestAccounts` — largest accounts when the public endpoint
  allows it (rate-limited; a failure is reported as unavailable, never zero).

The token itself lives on Solana; the verdict sheet links every token to its
Solscan page and GeckoTerminal pool page.

## Project status

- 2026-12-08: foundation — repo, CoinGecko key connectivity check, minimal
  agent (CLI + web UI + verdict engine).
- 2026-12-11: screenshots, a real sample verdict sheet (BONK) and the demo
  video added; submission package assembled for the 2026-12-15 deadline.
  The demo link is this repository: run `python3 server.py` for the web UI,
  or open the sample sheet under `docs/`.

## Demo video

1m41s walkthrough (unlisted YouTube): https://youtu.be/xD6dIA2xvGw

## Screenshots

Web UI — paste a mint, get a verdict:

![Web UI](screenshots/web-ui.svg)

Verdict sheet from a real live run (BONK, 2026-12-08 12:55 UTC; full sheet in
[`docs/sample-verdict-bonk-2026-12-08.html`](docs/sample-verdict-bonk-2026-12-08.html)):

![Verdict sheet](screenshots/verdict-sheet-bonk.svg)

The fixed thresholds every sheet is judged against:

![Thresholds](screenshots/thresholds.svg)
