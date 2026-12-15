"""日足の取得（Yahoo Finance の chart API を直接叩く。yfinance 不要）。"""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta, timezone

import requests

from .engine import Bar

JST = timezone(timedelta(hours=9))
URL = "https://query1.finance.yahoo.com/v8/finance/chart/{code}.T"
_cache: dict[str, dict[str, Bar]] = {}


def _load(code: str) -> dict[str, Bar]:
    if code in _cache:
        return _cache[code]
    bars: dict[str, Bar] = {}
    try:
        r = requests.get(URL.format(code=code), params={"range": "3mo", "interval": "1d"},
                         headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
        time.sleep(0.5)
        res = r.json()["chart"]["result"][0]
        q = res["indicators"]["quote"][0]
        for i, ts in enumerate(res.get("timestamp") or []):
            o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
            if None in (o, h, l, c):
                continue
            d = datetime.fromtimestamp(ts, JST).date().isoformat()
            bars[d] = Bar(d, float(o), float(h), float(l), float(c))
    except Exception:
        pass
    _cache[code] = bars
    return bars


def get_bar(code: str, day: str) -> Bar | None:
    """指定日の日足。休場日・取得失敗・場中（未確定）なら None。"""
    if day == datetime.now(JST).date().isoformat() and datetime.now(JST).hour < 16:
        return None  # 引け前は確定していない
    return _load(code).get(day)


def is_trading_day(day: str) -> bool:
    """トヨタの足があるかで営業日判定（祝日カレンダーを持たないための手抜き）。"""
    return get_bar("7203", day) is not None
