# RTL候補APIの追加契約レビュー

対象は `GET /api/v1/rtl-candidates`。既存の信号検索と要求検索の引数を維持し、
条件検索、遅延照合、書込み候補の照合ページを追加する。

| 形式 | 応答と制約 |
| --- | --- |
| requirement + condition | 条件識別子の読取り・制御候補と仮説照合 |
| requirement + deferChecks=1 | 候補集合と未実行の照合表示。照合処理は省略 |
| requirement + checkSignal/checkStart/checkEnd | 索引内の書込み範囲に限定した照合 |
| 上記 + checkOffset | 対応する受入条件を8件ずつ返す。nextOffset が null なら終端 |

すべて既存のsnapshot、artifact、module、セッション制約を共有する。
不正な引数は400、版・索引範囲が利用不能なら409、検索枠不足は429を返す。
照合結果は独立した1ビット入力の仮説で、承認や検証実行を変更しない。

互換性は既存形式の実HTTP応答と追加形式のOpenAPI検証で確認する。
正式な製品受入と独立レビューは別途必要。
