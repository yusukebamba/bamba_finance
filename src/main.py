"""ストップ高シミュレーター本体。

使い方:
  python -m src.main daily [--date YYYY-MM-DD]   # 引け後に1日1回
  python -m src.main backfill --from YYYY-MM-DD  # 過去日からまとめて実行
  python -m src.main report [--date YYYY-MM-DD]  # 「今日の収益は？」
"""
from __future__ import annotations

import argparse
from datetime import date, timedelta
from pathlib import Path

import yaml

from . import classify as clf
from .engine import Rule, open_position, step, is_locked
from .report import daily_text, summarize
from .store import Store

ROOT = Path(__file__).resolve().parent.parent


def load_config() -> dict:
    return yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))


def run_day(day: str, cfg: dict, st: Store, get_bar, fetch_list, trading_day) -> str:
    if not trading_day(day):
        return f"{day}: 休場日"
    rules = [Rule(**r) for r in cfg["rules"]]
    budget = cfg["budget_yen"]
    log = []

    # 1) 保有中ポジションをこの日の足で更新（新規より先に。新規は当日足で別途判定）
    for pid, p in st.open_positions():
        bar = get_bar(p.code, day)
        if bar is None:
            continue
        step(p, bar)
        st.save_position(pid, p)

    # 2a) 確認型: 前営業日までに「確認済み」になった銘柄を、この日の寄付きで買う
    for c in st.armed():
        if c["armed_day"] >= day:
            continue
        bar = get_bar(c["code"], day)
        if bar is None:
            continue
        if is_locked(bar):
            st.set_confirm(c["date"], c["code"], "unfilled", c["armed_day"]); continue
        for rule in rules:
            r2 = Rule(**{**rule.__dict__, "name": "確認 " + rule.name})
            p = open_position(r2, c, bar, budget)
            step(p, bar, is_entry_day=True)
            st.add_position(p)
        st.set_confirm(c["date"], c["code"], "entered", c["armed_day"]); log.append(f"確認型 買付 {c['name']} @{bar.open:,.0f}")

    # 2b) 確認型の判定: シグナル翌営業日の終値がストップ高の終値を上回ったか
    for c in st.unchecked_for_confirm():
        if c["date"] >= day:
            continue
        bar = get_bar(c["code"], day)
        if bar is None or not c.get("price"):
            st.set_confirm(c["date"], c["code"], "nodata"); continue
        if bar.close > c["price"]:
            st.set_confirm(c["date"], c["code"], "armed", day); log.append(f"確認OK {c['name']}")
        else:
            st.set_confirm(c["date"], c["code"], "rejected", day)

    # 2) 前営業日のシグナルを、この日の寄付きで買う（翌日型）
    for c in st.pending():
        if c["date"] >= day:
            continue
        bar = get_bar(c["code"], day)
        if bar is None:
            st.set_status(c["date"], c["code"], "nodata"); continue
        if is_locked(bar):
            st.set_status(c["date"], c["code"], "unfilled"); log.append(f"張り付き不成立 {c['name']}"); continue
        for rule in rules:
            p = open_position(rule, c, bar, budget)
            step(p, bar, is_entry_day=True)
            st.add_position(p)
        st.set_status(c["date"], c["code"], "entered"); log.append(f"買付 {c['name']} @{bar.open:,.0f}")

    # 3) この日のストップ高一覧 → 分類 → 翌営業日の候補に登録
    src = cfg["source"]
    rows = fetch_list(day, src["seed_url"], src.get("max_fetch", 15), src.get("sleep_sec", 1.5))
    if rows is None:
        log.append("ストップ高一覧が見つからず")
    else:
        for r in rows:
            r.update(clf.classify(r, cfg["classifier"]["model"]))
            ok, why = clf.is_selected(r, cfg["selection"])
            r["selected"], r["skip_reason"] = ok, why
            r["status"] = "pending" if ok else "skipped"
            st.add_candidate(r)
        log.append(f"S高{len(rows)}件 / 採用{sum(r['selected'] for r in rows)}件")

    st.mark_run(day, "; ".join(log))
    return f"{day}: " + "; ".join(log)


def add_benchmark(pos: list[dict], cfg: dict) -> None:
    """各取引と同じ買付日〜売却日に、S&P500 ETF(2558)を同額持っていた場合の損益を付ける。"""
    from .prices import get_bar
    code = cfg.get("benchmark_code", "2558")
    for p in pos:
        p["bench_pnl"] = None
        if not p.get("exit_date"):
            continue
        b0, b1 = get_bar(code, p["entry_date"]), get_bar(code, p["exit_date"])
        if b0 and b1:
            exit_px = b1.open if "翌寄" in (p.get("exit_reason") or "") or "窓" in (p.get("exit_reason") or "") else b1.close
            p["bench_pnl"] = cfg["budget_yen"] * (exit_px / b0.open - 1)


def export(cfg: dict, st: Store, out_dir: Path) -> None:
    """スプレッドシート転記用に CSV を書き出す（summary / trades / candidates）。"""
    import csv
    out_dir.mkdir(parents=True, exist_ok=True)
    pos = st.all_positions()
    add_benchmark(pos, cfg)
    tables = {
        "summary": summarize(pos, cfg["tax_rate"]),
        "trades": [{k: (round(v, 1) if isinstance(v, float) else v) for k, v in p.items()
                    if k not in ("tp_price", "sl_price", "shares", "exit_pending", "max_days", "mode")}
                   for p in pos],
        "candidates": st.candidates(),
    }
    for name, rows in tables.items():
        with open(out_dir / f"{name}.csv", "w", newline="", encoding="utf-8") as f:
            if rows:
                w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                w.writeheader(); w.writerows(rows)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["daily", "backfill", "report", "export"])
    ap.add_argument("--date", default=date.today().isoformat())
    ap.add_argument("--from", dest="start")
    ap.add_argument("--db", default=str(ROOT / "data" / "sim.db"))
    a = ap.parse_args()

    cfg, st = load_config(), Store(a.db)
    from .prices import get_bar, is_trading_day
    from .source_stopdaka import fetch_for_date

    if a.cmd == "report":
        print(daily_text(st.all_positions(), a.date, cfg["tax_rate"]))
        return
    if a.cmd == "export":
        export(cfg, st, ROOT / "out"); print("out/ に書き出し"); return

    days = [a.date]
    if a.cmd == "backfill":
        d, end = date.fromisoformat(a.start), date.fromisoformat(a.date)
        days = []
        while d <= end:
            if d.weekday() < 5:
                days.append(d.isoformat())
            d += timedelta(days=1)

    for day in days:
        if st.has_run(day):
            print(f"{day}: 実行済みのためスキップ"); continue
        print(run_day(day, cfg, st, get_bar, fetch_for_date, is_trading_day))
    export(cfg, st, ROOT / "out")
    print(daily_text(st.all_positions(), days[-1], cfg["tax_rate"]))


if __name__ == "__main__":
    main()
