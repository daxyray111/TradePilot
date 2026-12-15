"""Each function returns a list aligned to the input; None until enough data."""
from statistics import fmean, pstdev


def sma(v, n):
    return [fmean(v[i - n + 1:i + 1]) if i >= n - 1 else None for i in range(len(v))]


def _smooth(v, n, alpha):
    out = [None] * len(v)
    if len(v) >= n:
        out[n - 1] = fmean(v[:n])
        for i in range(n, len(v)):
            out[i] = out[i - 1] + alpha * (v[i] - out[i - 1])
    return out


def ema(v, n):
    return _smooth(v, n, 2 / (n + 1))


def rsi(close, n=14):
    d = [b - a for a, b in zip(close, close[1:])]
    up = _smooth([max(x, 0) for x in d], n, 1 / n)
    down = _smooth([max(-x, 0) for x in d], n, 1 / n)
    return [None] * min(1, len(close)) + [
        None if u is None else 50.0 if u == w == 0 else 100 * u / (u + w) for u, w in zip(up, down)]


def macd(close):
    line = [None if a is None or b is None else a - b for a, b in zip(ema(close, 12), ema(close, 26))]
    valid = [x for x in line if x is not None]
    signal = [None] * (len(line) - len(valid)) + ema(valid, 9)
    return line, signal


def atr(high, low, close, n=14):
    tr = [max(high[i] - low[i], abs(high[i] - close[i - 1]), abs(low[i] - close[i - 1]))
          for i in range(1, len(close))]
    return [None] * min(1, len(close)) + _smooth(tr, n, 1 / n)


def bollinger(close, n=20, k=2):
    mid = sma(close, n)
    dev = [pstdev(close[i - n + 1:i + 1]) if i >= n - 1 else 0 for i in range(len(close))]
    return ([None if m is None else m + k * s for m, s in zip(mid, dev)],
            [None if m is None else m - k * s for m, s in zip(mid, dev)])


def stochastic(high, low, close, n=14):
    out = [None] * len(close)
    for i in range(n - 1, len(close)):
        hi, lo = max(high[i - n + 1:i + 1]), min(low[i - n + 1:i + 1])
        out[i] = 50.0 if hi == lo else 100 * (close[i] - lo) / (hi - lo)
    return out
