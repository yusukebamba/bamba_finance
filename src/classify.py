"""材料の分類。Claude API があれば使い、無ければキーワードで分類する。

category:
  A = 業績・株主還元（上方修正、好決算、増配、自社株買い）
  B = 企業イベント（提携、受注、新製品、IPO、指数採用など）
  C = 思惑・テーマ・材料不明
flags:
  dilution = 第三者割当、新株予約権、MSCB、株価予約取引など
  tob      = TOB、MBO、完全子会社化、株式交換
"""
from __future__ import annotations

import json
import os
import re

PROMPT = """あなたは日本株の材料を分類する係です。次のストップ高銘柄の材料を分類し、JSONだけを返してください。

銘柄: {name}（{code}）
材料: {material}

分類:
- "A": 業績・株主還元（上方修正、好決算、増配、自社株買い）
- "B": 企業イベント（提携、受注、新製品、IPO、指数採用など、業績の数字以外の具体的な出来事）
- "C": 思惑・テーマ連想・材料不明

返答形式（JSONのみ）:
{{"category": "A|B|C", "dilution": true/false, "tob": true/false, "reason": "20字以内"}}
dilution は第三者割当・新株予約権・MSCB・株価予約取引などの希薄化材料なら true。
tob はTOB・MBO・完全子会社化・株式交換なら true。"""

KW = {
    "tob": ["TOB", "MBO", "公開買付", "完全子会社", "株式交換"],
    "dilution": ["第三者割当", "新株予約権", "MSCB", "株価予約", "増資", "行使価額"],
    "A": ["上方修正", "増益", "好決算", "最高益", "増配", "自社株買い", "黒字", "上振れ", "復配"],
    "B": ["提携", "受注", "採択", "発注", "共同開発", "IPO", "新規上場", "導入", "契約", "承認"],
}


def _keyword(material: str) -> dict:
    has = lambda k: any(w in material for w in KW[k])
    cat = "A" if has("A") else "B" if has("B") else "C"
    return {"category": cat, "dilution": has("dilution"), "tob": has("tob"), "reason": "keyword"}


def classify(cand: dict, model: str) -> dict:
    material = cand.get("material") or ""
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return _keyword(material)
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=key)
        msg = client.messages.create(
            model=model, max_tokens=200,
            messages=[{"role": "user", "content": PROMPT.format(**cand)}],
        )
        text = msg.content[0].text
        data = json.loads(re.search(r"\{.*\}", text, re.S).group(0))
        assert data["category"] in ("A", "B", "C")
        return {"category": data["category"], "dilution": bool(data.get("dilution")),
                "tob": bool(data.get("tob")), "reason": str(data.get("reason", ""))[:40]}
    except Exception as e:  # API失敗時はキーワードで続行
        r = _keyword(material)
        r["reason"] = f"fallback:{type(e).__name__}"
        return r


def is_selected(c: dict, sel: dict) -> tuple[bool, str]:
    if sel.get("close_limit_only") and not c["close_limit"]:
        return False, "一時S高のみ"
    if sel.get("exclude_tob") and c["tob"]:
        return False, "TOB系"
    if sel.get("exclude_dilution") and c["dilution"]:
        return False, "希薄化"
    mp = sel.get("max_price")
    if mp and c.get("price") and c["price"] > mp:
        return False, f"{mp}円超"
    if c["category"] not in sel.get("categories", ["A", "B", "C"]):
        return False, "分類対象外"
    return True, ""
