# bamba_finance — ストップ高の架空売買シミュレーター

毎営業日の引け後に Claude のスケジュールタスクが1回動かし、次の流れを回す。お金は一切動かない。

1. その日のストップ高一覧を取得（kabu.kininew.net の日別ページ）
2. 材料を分類（A=業績・還元 / B=企業イベント / C=思惑・不明、希薄化・TOBフラグ）
3. 条件に合う銘柄を「翌営業日の寄付きで5万円分買った」ことにする（張り付きで寄らなければ不成立＝S株と同じ）
4. `config.yaml` の出口ルールを全部同時に当てて決済
5. `data/sim.db`（正本）を更新し、`out/*.csv` を書き出してコミット。CSV は Claude のスプレッドシートに転記する

## コマンド

```bash
pip install -r requirements.txt
python3 -m src.main daily                       # 今日の分（16時以降に実行）
python3 -m src.main daily --date 2026-12-15     # 日付指定
python3 -m src.main backfill --from 2026-12-01  # 過去日からまとめて
python3 -m src.main report                      # 今日の収益
python3 tests/test_sim.py                       # ネット不要のテスト
```

必要な通信先: `query1.finance.yahoo.com`（株価）、`kabu.kininew.net`（ストップ高一覧）

## ルールを変える
`config.yaml` の `rules` を編集。kind は `pct`（%）・`yen`（円）・`hold`（日数だけ）。
mode は `intraday`（逆指値が使える単元株）と `sutkabu`（終値で判定して翌寄付きで決済）。
ルールを変えたら、過去分と混ざらないよう `data/sim.db` を別名に退避してから backfill し直すとよい。

## 判定の約束ごと（保守的寄り）
- 同じ日に利確と損切りの両方に届いたら、損切りが先とみなす
- 窓開けで水準を超えて始まったら、寄付きの値段で決済
- 買付日の寄付きが1本値（高値＝安値）なら、S株は約定しないので不成立
- 利益の合計がプラスのときだけ税金 20.315% を引いて「税引後」を出す

## 注意
- 取得元サイトのHTMLが変わると `src/source_stopdaka.py` の `parse_page()` が壊れる
- 取得元の利用規約は各自で確認。アクセスは1.5秒間隔
- Yahoo の chart API は非公式。値が欠けた日は `nodata` として飛ばす
- ANTHROPIC_API_KEY が無い環境ではキーワードで分類する
