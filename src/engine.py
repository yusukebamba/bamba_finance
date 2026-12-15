"""架空売買エンジン（ネット非依存・純粋ロジック）。

1日1本の日足(OHLC)を受け取り、ポジションの決済判定をする。
- 同じ日に利確と損切りの両方に届いた場合は、保守的に損切りを先とみなす。
- 寄付きで既に水準を超えていたら（窓開け）、寄付きの値段で決済する。
- mode="intraday": 逆指値が使える単元株を想定。日中に水準へ届いたらその値段で決済。
- mode="sutkabu" : S株を想定。終値で水準を超えていたら、翌営業日の寄付きで決済。
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional


@dataclass
class Bar:
    date: str
    open: float
    high: float
    low: float
    close: float


@dataclass
class Rule:
    name: str
    kind: str                 # "pct" | "yen" | "hold"
    tp: float = 0.0           # pct: 10 -> +10% / yen: 1000 -> +1000円
    sl: float = 0.0
    max_days: int = 0         # 0 = 無制限（安全のため safety_days で打ち切り）
    mode: str = "intraday"    # "intraday" | "sutkabu"


@dataclass
class Position:
    rule: str
    code: str
    name: str
    category: str
    signal_date: str
    entry_date: str
    entry_price: float
    shares: float
    tp_price: Optional[float]
    sl_price: Optional[float]
    max_days: int
    mode: str
    days_held: int = 0
    exit_pending: Optional[str] = None   # sutkabu: 翌寄付きで決済する理由
    exit_date: Optional[str] = None
    exit_price: Optional[float] = None
    exit_reason: Optional[str] = None

    @property
    def is_open(self) -> bool:
        return self.exit_date is None

    @property
    def pnl(self) -> Optional[float]:
        if self.exit_price is None:
            return None
        return (self.exit_price - self.entry_price) * self.shares

    def to_dict(self) -> dict:
        d = asdict(self)
        d["pnl"] = self.pnl
        return d


SAFETY_DAYS = 60  # 出口が来ないポジションを永遠に抱えないための上限


def is_locked(bar: Bar) -> bool:
    """1本値（張り付き）ならS株は約定しない、とみなす。"""
    return bar.high == bar.low


def open_position(rule: Rule, cand: dict, bar: Bar, budget: float) -> Position:
    entry = bar.open
    shares = budget / entry
    if rule.kind == "pct":
        tp = entry * (1 + rule.tp / 100)
        sl = entry * (1 - rule.sl / 100)
    elif rule.kind == "yen":
        tp = entry + rule.tp / shares
        sl = entry - rule.sl / shares
    else:  # hold
        tp = sl = None
    return Position(
        rule=rule.name, code=cand["code"], name=cand["name"],
        category=cand.get("category", "?"), signal_date=cand["date"],
        entry_date=bar.date, entry_price=entry, shares=shares,
        tp_price=tp, sl_price=sl, max_days=rule.max_days, mode=rule.mode,
    )


def _close(p: Position, bar: Bar, price: float, reason: str) -> None:
    p.exit_date, p.exit_price, p.exit_reason = bar.date, price, reason


def step(p: Position, bar: Bar, is_entry_day: bool = False) -> None:
    """その日の足でポジションを更新する。"""
    if not p.is_open:
        return
    p.days_held += 1

    # S株: 前日終値で決まった決済を、この日の寄付きで執行
    if p.exit_pending and not is_entry_day:
        _close(p, bar, bar.open, p.exit_pending)
        return

    if p.tp_price is not None:
        if p.mode == "intraday":
            # 窓開け（寄付きで既に超えている）
            if not is_entry_day and bar.open <= p.sl_price:
                return _close(p, bar, bar.open, "損切り(窓)")
            if not is_entry_day and bar.open >= p.tp_price:
                return _close(p, bar, bar.open, "利確(窓)")
            hit_sl = bar.low <= p.sl_price
            hit_tp = bar.high >= p.tp_price
            if hit_sl:  # 両方届いた日は損切り優先（保守的）
                return _close(p, bar, p.sl_price, "損切り")
            if hit_tp:
                return _close(p, bar, p.tp_price, "利確")
        else:  # sutkabu: 終値で判定 → 翌寄付き
            if bar.close <= p.sl_price:
                p.exit_pending = "損切り(S株・翌寄)"
            elif bar.close >= p.tp_price:
                p.exit_pending = "利確(S株・翌寄)"

    limit = p.max_days or SAFETY_DAYS
    if p.days_held >= limit and p.exit_pending is None:
        _close(p, bar, bar.close, f"{limit}日経過")
