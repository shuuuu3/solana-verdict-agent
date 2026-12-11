"""CoinGecko Pro API client (stdlib only).

Uses the Analyst plan key from the COINGECKO_API_KEY environment variable.
Never log or print the key. All calls go through curl-free urllib with a
short timeout; failures return (None, error) instead of raising.
"""
import json
import os
import urllib.request
import urllib.error

BASE = "https://pro-api.coingecko.com/api/v3"


class CoinGeckoClient:
    def __init__(self, api_key=None):
        self.api_key = api_key or os.environ.get("COINGECKO_API_KEY", "")
        self.calls = 0

    def _get(self, path):
        """Return (parsed_json, None) or (None, error_string)."""
        url = BASE + path
        req = urllib.request.Request(url, headers={
            "x-cg-pro-api-key": self.api_key,
            "Accept": "application/json",
            "User-Agent": "solana-verdict-agent/0.1",
        })
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                self.calls += 1
                return json.loads(resp.read().decode("utf-8")), None
        except urllib.error.HTTPError as e:
            try:
                body = e.read().decode("utf-8")[:300]
            except Exception:
                body = ""
            return None, "coingecko HTTP %s %s" % (e.code, body)
        except Exception as e:  # network / timeout / decode
            return None, "coingecko request failed: %s" % e

    def onchain_token(self, mint):
        return self._get("/onchain/networks/solana/tokens/%s" % mint)

    def onchain_pools(self, mint, page=1):
        return self._get("/onchain/networks/solana/tokens/%s/pools?page=%d" % (mint, page))

    def onchain_token_info(self, mint):
        return self._get("/onchain/networks/solana/tokens/%s/info" % mint)

    def onchain_top_holders(self, mint):
        return self._get("/onchain/networks/solana/tokens/%s/top_holders" % mint)

    def market_chart_7d(self, coin_id):
        return self._get(
            "/coins/%s/market_chart?vs_currency=usd&days=7" % coin_id)

    def key_status(self):
        return self._get("/key")
