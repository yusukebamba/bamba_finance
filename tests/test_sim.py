"""ネット不要のテスト。架空の株価と架空のストップ高一覧で1週間回す。"""
import sys, tempfile, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from src.engine import Bar, Rule, open_position, step
from src.main import run_day, load_config
from src.report import daily_text, summarize
from src.store import Store
from src.source_stopdaka import parse_page
from src.classify import _keyword, is_selected


def test_engine_intraday_tp_sl():
    r = Rule("t", "pct", tp=10, sl=8, max_days=5)
    c = {"code": "0001", "name": "X", "date": "2026-12-14", "category": "A"}
    p = open_position(r, c, Bar("d1", 100, 105, 99, 104), 50000)
    step(p, Bar("d1", 100, 105, 99, 104), is_entry_day=True)
    assert p.is_open
    step(p, Bar("d2", 104, 111, 103, 110))
    assert p.exit_reason == "利確" and round(p.pnl) == 5000


def test_engine_both_hit_is_stop():
    r = Rule("t", "pct", tp=10, sl=8)
    p = open_position(r, {"code": "1", "name": "X", "date": "d0"}, Bar("d1", 100, 100, 100, 100), 50000)
    step(p, Bar("d2", 100, 120, 80, 100))
    assert p.exit_reason == "損切り" and round(p.pnl) == -4000


def test_engine_gap_down():
    r = Rule("t", "yen", tp=1000, sl=800)
    p = open_position(r, {"code": "1", "name": "X", "date": "d0"}, Bar("d1", 500, 500, 500, 500), 50000)
    step(p, Bar("d2", 450, 455, 440, 445))  # 窓開けで-10%
    assert p.exit_reason == "損切り(窓)" and round(p.pnl) == -5000


def test_engine_sutkabu_next_open():
    r = Rule("t", "pct", tp=10, sl=8, mode="sutkabu")
    p = open_position(r, {"code": "1", "name": "X", "date": "d0"}, Bar("d1", 100, 100, 100, 100), 50000)
    step(p, Bar("d2", 100, 100, 90, 91))       # 終値で-9% → 翌寄付き決済予約
    assert p.is_open and p.exit_pending
    step(p, Bar("d3", 85, 88, 84, 86))
    assert p.exit_price == 85 and round(p.pnl) == -7500


def test_engine_hold_max_days():
    r = Rule("t", "hold", max_days=1)
    p = open_position(r, {"code": "1", "name": "X", "date": "d0"}, Bar("d1", 100, 110, 95, 106), 50000)
    step(p, Bar("d1", 100, 110, 95, 106), is_entry_day=True)
    assert p.exit_reason == "1日経過" and round(p.pnl) == 3000


HTML = """<html><head><title>2026年12月11日のストップ高銘柄</title></head><body>
<h1>12月11日のストップ高銘柄</h1><p>2026年12月11日にストップ高した銘柄の一覧です。</p>
<table><tr><th>コード</th><th>銘柄名</th><th>株価</th><th>前日比</th><th>時価総額</th><th>材料</th></tr>
<tr><td>215A☆</td><td>タイミー</td><td>1,615</td><td>+300</td><td>1,630億円</td><td>好決算、最終益前年同期比44.8％増</td></tr>
<tr><td>2667</td><td>イメージワン</td><td>79</td><td>+8</td><td>12.2億円</td><td>子会社が機能性糸の初期製造を発注</td></tr>
<tr><td>9632☆</td><td>スバル</td><td>6,950</td><td>+1,000</td><td>925億円</td><td>TOB、完全子会社化を目的としてTOBを発表</td></tr>
</table><a href="/stopdaka/8936.html">12月10日</a></body></html>"""


def test_parse_and_classify():
    d, rows, links = parse_page(HTML)
    assert d == "2026-12-11" and len(rows) == 3
    assert rows[0]["code"] == "215A" and rows[0]["close_limit"] and rows[0]["price"] == 1615
    assert not rows[1]["close_limit"]
    assert links == ["https://kabu.kininew.net/stopdaka/8936.html"]
    sel = {"close_limit_only": True, "exclude_dilution": True, "exclude_tob": True, "categories": ["A", "B", "C"]}
    picks = []
    for r in rows:
        r.update(_keyword(r["material"]))
        picks.append(is_selected(r, sel))
    assert picks[0] == (True, "") and rows[0]["category"] == "A"
    assert picks[1] == (False, "一時S高のみ")
    assert picks[2] == (False, "TOB系")


def test_full_week():
    os.environ.pop("ANTHROPIC_API_KEY", None)
    cfg = load_config()
    prices = {  # 架空: タイミーは上昇、別銘柄は急落、もう1つは張り付き
        "215A": {"2026-12-14": (1700, 1790, 1680, 1780), "2026-12-15": (1790, 1900, 1770, 1880),
                 "2026-12-16": (1880, 1890, 1700, 1720)},
        "1111": {"2026-12-14": (500, 505, 440, 450), "2026-12-15": (440, 445, 400, 410),
                 "2026-12-16": (410, 420, 405, 415)},
        "2222": {"2026-12-14": (800, 800, 800, 800)},
    }
    lists = {
        "2026-12-11": [
            {"date": "2026-12-11", "code": "215A", "name": "タイミー", "close_limit": True, "price": 1615,
             "change": 300, "mcap": "", "material": "好決算、上方修正"},
            {"date": "2026-12-11", "code": "1111", "name": "夢テック", "close_limit": True, "price": 500,
             "change": 80, "mcap": "", "material": "量子コンピューター関連として思惑"},
            {"date": "2026-12-11", "code": "2222", "name": "張付工業", "close_limit": True, "price": 700,
             "change": 100, "mcap": "", "material": "大手と業務提携"},
        ]}

    def get_bar(code, day):
        t = prices.get(code, {}).get(day)
        return Bar(day, *t) if t else None

    def fetch_list(day, *a):
        return [dict(r) for r in lists.get(day, [])]

    with tempfile.TemporaryDirectory() as tmp:
        st = Store(os.path.join(tmp, "t.db"))
        for d in ["2026-12-11", "2026-12-14", "2026-12-15", "2026-12-16"]:
            print(run_day(d, cfg, st, get_bar, fetch_list, lambda x: True))
        pos = st.all_positions()
        base = [x for x in pos if not x["rule"].startswith("確認 ")]
        conf = [x for x in pos if x["rule"].startswith("確認 ")]
        assert len(base) == 2 * len(cfg["rules"])           # 張り付きの1銘柄は不成立
        # 確認型: タイミーは翌日終値1780 > S高終値1615 → 12/15寄付きで買付。夢テックは450 < 500 で見送り
        assert {x["code"] for x in conf} == {"215A"} and conf[0]["entry_date"] == "2026-12-15"
        statuses = {c["code"]: c["status"] for c in st.candidates()}
        assert statuses == {"215A": "entered", "1111": "entered", "2222": "unfilled"}
        print(daily_text(pos, "2026-12-16", cfg["tax_rate"]))
        for row in summarize(pos, cfg["tax_rate"]):
            print(row)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("OK", name)
