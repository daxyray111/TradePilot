"""Broker adapters. Only sandbox endpoints exist in this code: there is no live trading path."""
import hashlib, hmac, time
from abc import ABC, abstractmethod
from urllib.parse import urlencode
import httpx


class BrokerError(Exception):
    """The broker answered and refused."""
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


class Unknown(Exception):
    """No reliable answer: the request may or may not have taken effect."""


class BrokerAdapter(ABC):
    capabilities: dict

    @abstractmethod
    def get_account(self) -> dict: ...
    @abstractmethod
    def get_balances(self) -> list: ...
    @abstractmethod
    def get_instruments(self) -> list: ...
    @abstractmethod
    def get_market_data(self, symbol: str) -> dict: ...
    @abstractmethod
    def get_orders(self) -> list: ...
    @abstractmethod
    def get_order(self, symbol: str, client_id: str) -> dict: ...
    @abstractmethod
    def submit_order(self, symbol, side, type, quantity, price, client_id) -> dict: ...
    @abstractmethod
    def cancel_order(self, symbol: str, client_id: str) -> dict: ...

    def authenticate(self):
        return self.get_account()

    connect = authenticate

    def get_positions(self):  # spot holdings are the positions
        return self.get_balances()

    def modify_order(self, *_):
        raise BrokerError("This broker does not support order changes. Cancel and place a new order.")


class BinanceTestnet(BrokerAdapter):
    base = "https://testnet.binance.vision/api/v3"
    capabilities = {"name": "Binance Spot Testnet", "sandbox": True, "markets": ["crypto"],
                    "order_types": ["market", "limit"], "modify": False, "short": False}

    def __init__(self, key: str, secret: str, transport=None):
        self.secret = secret.encode()
        self.client = httpx.Client(timeout=10, transport=transport, headers={"X-MBX-APIKEY": key})

    def _call(self, method, path, signed=True, **params):
        query = urlencode(params)
        if signed:
            query = urlencode({**params, "recvWindow": 5000, "timestamp": int(time.time() * 1000)})
            query += "&signature=" + hmac.new(self.secret, query.encode(), hashlib.sha256).hexdigest()
        try:
            r = self.client.request(method, f"{self.base}{path}?{query}")
        except httpx.HTTPError:
            raise Unknown("No response from the broker")
        if r.status_code >= 500:
            raise Unknown("The broker returned a server error")
        try:
            data = r.json()
        except ValueError:
            raise Unknown("Unreadable broker response")
        if r.status_code >= 400:
            raise BrokerError(data.get("msg", "Request refused"), data.get("code"))
        return data

    def get_account(self):
        return self._call("GET", "/account")

    def get_balances(self):
        return [b for b in self.get_account()["balances"] if float(b["free"]) or float(b["locked"])]

    def get_instruments(self):
        return self._call("GET", "/exchangeInfo", signed=False)["symbols"]

    def get_market_data(self, symbol):
        return self._call("GET", "/ticker/price", signed=False, symbol=symbol)

    def get_orders(self):
        return self._call("GET", "/openOrders")

    def get_order(self, symbol, client_id):
        return self._call("GET", "/order", symbol=symbol, origClientOrderId=client_id)

    def submit_order(self, symbol, side, type, quantity, price, client_id):
        extra = {"price": format(price, "f"), "timeInForce": "GTC"} if type == "limit" else {}
        return self._call("POST", "/order", symbol=symbol, side=side.upper(), type=type.upper(),
                          quantity=format(quantity, "f"), newClientOrderId=client_id, **extra)

    def cancel_order(self, symbol, client_id):
        return self._call("DELETE", "/order", symbol=symbol, origClientOrderId=client_id)


class BinanceLive(BinanceTestnet):
    """REAL money. Reachable only when LIVE_TRADING is true."""
    base = "https://api.binance.com/api/v3"
    capabilities = {**BinanceTestnet.capabilities, "name": "Binance Spot (real money)", "sandbox": False}

    def connect(self):
        self.base = "https://api.binance.com/sapi/v1"
        try:
            rights = self._call("GET", "/account/apiRestrictions")
        finally:
            del self.base
        if rights.get("enableWithdrawals", True):
            raise BrokerError("Use an API key with withdrawals turned OFF")
        return self.get_account()


REGISTRY = {"binance_testnet": BinanceTestnet, "binance_live": BinanceLive}
