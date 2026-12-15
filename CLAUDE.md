# bamba_finance 用の指示

ストップ高銘柄の架空売買シミュレーター。実際のお金は動かない。本物の発注コードは書かないこと。

## 毎日の実行（スケジュールタスクから呼ばれる）
1. `pip install --break-system-packages -q -r requirements.txt`
2. `python3 -m src.main daily`（日付省略で今日。16時前は当日の足が未確定なので取れない）
3. 失敗したら `--date` で取りこぼした日を個別に実行（`runs` テーブルにある日は自動でスキップされる）
4. `data/sim.db` と `out/*.csv` をコミットして push（メッセージ例: `daily: 2026-12-15`）
5. `out/summary.csv` と `out/trades.csv` の内容を、Claude のスプレッドシート「ストップ高シミュレーター」に転記

## 「今日の収益は？」と聞かれたら
`python3 -m src.main report --date <YYYY-MM-DD>` を実行し、ルール別の今日の損益・明細・累計を短く答える。
分類別（A/B/C）の差は `out/summary.csv` を見る。
