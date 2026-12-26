# 変更影響の証跡再利用

GUI-016 の CH13・CH14、CH-T33〜36 に対応するローカルの評価と承認記録を扱う。
旧 Run とその結果は変更しない。再利用の承認は新規実行や現行 PASS を意味しない。

## 評価

`impact_evidence_reuse.assess(old, new, run_record_id)` は同一プロジェクト・同一 profile の異なる固定版モデルを受け取る。旧 Run は実データまたは imported で、旧版で検証済みかつ command artifact の照合済みである必要がある。結果 artifact は旧新で同一内容を要求する。合成証跡や不明な証跡は対象外とする。

各 checkpoint の義務・要求から既知の trace、anchor、artifact、パタン、要求の依存を双方向に探索する。関連レコードまたは artifact の変更は `STALE`、未解決参照や探索上限は `PENDING_RECHECK` とする。関連が変わらず profile 全体の入力が変わった場合も `PENDING_RECHECK` とする。入力と既知依存が一致しても自動承認せず `REUSE_CANDIDATE` を返す。探索は未宣言の依存の不存在を証明しない。

## 承認と失効

`read_review` は固定版・profile・Run・checkpoint・入力・依存集合・規則版の binding digest に一致する最新判断だけを読む。`record_review` は expected digest と version を照合し、request ID を使って二重保存を防ぐ。承認には意味射影、仮定、checker、刺激、tool policy、依存閉包の根拠、依存完全性の明示、空の未解決範囲と frontier が必要となる。profile 入力の変更がある場合は、変更した各 digest に対する `input_change_basis` の根拠も必要となる。既知依存の変更や未解決参照がある場合は承認できない。承認取消は新しい判断として保存する。

記録先は `.sael/impact/evidence-reuse.sqlite3`。ローカルの journal として扱う。API はセッションを認可し、確認者名は自己申告として `identityVerified=false` を記録する。個人の本人確認は行わない。根拠は人手による判断であり、意味同値性を自動証明するものではない。結果の `currentPass` は常に false とし、承認後も `reusedResults` は元の結果として表示する。API の依存一覧は件数付きの先頭プレビューで、判断時の digest は全件に結び付く。
