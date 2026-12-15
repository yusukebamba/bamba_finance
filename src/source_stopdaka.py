"""ストップ高一覧の取得（kabu.kininew.net の日別ページをパース）。

ページ構造が変わったら parse_page() を直す。Claude Code に
「このURLのHTMLを見て parse_page を直して」と頼むのが早い。
"""
from __future__ import annotations

import re
import time
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

UA = "Mozilla/5.0 (stopdaka-sim; personal research, 1 req/1.5s)"
CODE_RE = re.compile(r"^([0-9][0-9A-Z]{3})\s*(☆)?")
DATE_RE = re.compile(r"(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日")
LINK_RE = re.compile(r"/stopdaka/\d+\.html$")
_PAGES: dict[str, tuple] = {}  # 同じ実行内でのページキャッシュ


def _num(s: str):
    s = s.replace(",", "").replace("円", "").replace("+", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def parse_page(html: str) -> tuple[str | None, list[dict], list[str]]:
    """(日付YYYY-MM-DD, 銘柄リスト, 他の日別ページへのリンク) を返す。"""
    soup = BeautifulSoup(html, "html.parser")
    head = (soup.find("h1") or soup.find("title") or soup).get_text(" ", strip=True)
    m = DATE_RE.search(head) or DATE_RE.search(soup.get_text(" ", strip=True)[:500])
    date = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}" if m else None

    rows: list[dict] = []
    for tr in soup.select("table tr"):
        tds = [td.get_text(" ", strip=True) for td in tr.find_all(["td", "th"])]
        if len(tds) < 6:
            continue
        cm = CODE_RE.match(tds[0])
        if not cm:
            continue
        rows.append({
            "date": date,
            "code": cm.group(1),
            "close_limit": bool(cm.group(2)) or "☆" in tds[0],
            "name": tds[1],
            "price": _num(tds[2]),
            "change": _num(tds[3]),
            "mcap": tds[4],
            "material": tds[5],
        })

    links = sorted({urljoin("https://kabu.kininew.net", a["href"])
                    for a in soup.find_all("a", href=True) if LINK_RE.search(a["href"])})
    return date, rows, links


def fetch_for_date(target: str, seed_url: str, max_fetch: int = 15, sleep_sec: float = 1.5) -> list[dict] | None:
    """目的日のストップ高一覧を探して返す。見つからなければ None。"""
    queue, seen = [seed_url], set()
    s = requests.Session()
    s.headers["User-Agent"] = UA
    while queue and len(seen) < max_fetch:
        # ページIDが大きいほど新しい → 新しい順にたどる
        queue.sort(key=lambda u: int(re.search(r"(\d+)\.html", u).group(1)), reverse=True)
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        if url not in _PAGES:
            r = s.get(url, timeout=20)
            time.sleep(sleep_sec)
            if r.status_code != 200:
                continue
            _PAGES[url] = parse_page(r.text)
        date, rows, links = _PAGES[url]
        if date == target:
            return rows
        queue.extend(l for l in links if l not in seen)
    return None
