"""Market data providers. Add one by implementing candles() and tickers()."""
import json, time
import httpx


class Binance:
    name = "Binance spot (public market data)"
    base = "https://data-api.binance.vision/api/v3"

    def __init__(self, transport=None):
        self.client = httpx.Client(timeout=8, transport=transport)

    def _get(self, path, **params):
        r = self.client.get(self.base + path, params=params)
        r.raise_for_status()
        return r.json()

    def candles(self, symbol: str, timeframe: str, limit: int = 300):
        rows = self._get("/klines", symbol=symbol, interval=timeframe, limit=limit)
        return [{"time": k[0] // 1000, "open": k[1], "high": k[2], "low": k[3], "close": k[4], "volume": k[5]}
                for k in rows]

    def tickers(self, symbols: list[str]):
        rows = self._get("/ticker/24hr", symbols=json.dumps(symbols, separators=(",", ":")))
        return [{"symbol": r["symbol"], "price": r["lastPrice"], "change_percent": r["priceChangePercent"],
                 "time": r["closeTime"] // 1000, "quote_volume": r.get("quoteVolume", "0")} for r in rows]

    def all_24h(self):
        return self._get("/ticker/24hr")

    def sparkline(self, symbol: str, points: int = 24):
        return [float(k[4]) for k in self._get("/klines", symbol=symbol, interval="1h", limit=points)]


provider = Binance()
