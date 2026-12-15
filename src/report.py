"""集計。スプレッドシートの summary タブと `report` コマンドの両方で使う。"""
from __future__ import annotations

from collections import defaultdict


def summarize(positions: list[dict], tax_rate: float) -> list[dict]:
    """ルール × 分類ごとの成績（決済済みのみ）。"""
    g = defaultdict(list)
    bench = defaultdict(float)
    for p in positions:
        if p.get("exit_date"):
            for key in ((p["rule"], p["category"]), (p["rule"], "全体")):
                g[key].append(p["pnl"])
                bench[key] += p.get("bench_pnl") or 0
    rows = []
    for (rule, cat), pnls in sorted(g.items()):
        n, total = len(pnls), sum(pnls)
        wins = sum(1 for x in pnls if x > 0)
        rows.append({
            "rule": rule, "category": cat, "trades": n,
            "win_rate": round(100 * wins / n, 1),
            "avg_pnl": round(total / n),
            "total_pnl": round(total),
            "after_tax": round(total * (1 - tax_rate) if total > 0 else total),
            "worst": round(min(pnls)), "best": round(max(pnls)),
            "sp500_same_days": round(bench[(rule, cat)]),
        })
    return rows


def daily_text(positions: list[dict], day: str, tax_rate: float) -> str:
    """「今日の収益は？」に答えるための文章。"""
    closed_today = [p for p in positions if p.get("exit_date") == day]
    entered_today = [p for p in positions if p.get("entry_date") == day]
    still_open = [p for p in positions if not p.get("exit_date")]
    lines = [f"■ {day} のシミュレーション結果"]

    by_rule = defaultdict(float)
    for p in closed_today:
        by_rule[p["rule"]] += p["pnl"]
    if closed_today:
        lines.append("今日決済した分（ルール別）:")
        for r, v in sorted(by_rule.items()):
            lines.append(f"  {r}: {v:+,.0f}円")
        lines.append("明細:")
        for p in closed_today:
            lines.append(f"  [{p['rule']}] {p['name']}({p['code']}/{p['category']}) "
                         f"{p['entry_price']:,.0f}→{p['exit_price']:,.0f}円 {p['pnl']:+,.0f}円 {p['exit_reason']}")
    else:
        lines.append("今日決済した取引はなし。")

    if entered_today:
        names = sorted({f"{p['name']}({p['code']}/{p['category']})" for p in entered_today})
        lines.append(f"今日の寄付きで買った銘柄: {', '.join(names)}")
    lines.append(f"保有中のポジション: {len(still_open)}件")

    lines.append("累計（ルール別・全分類）:")
    for row in summarize(positions, tax_rate):
        if row["category"] == "全体":
            lines.append(f"  {row['rule']}: {row['trades']}回 勝率{row['win_rate']}% "
                         f"累計{row['total_pnl']:+,}円（税引後{row['after_tax']:+,}円）")
    return "\n".join(lines)
