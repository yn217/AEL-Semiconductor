# #319 クロック・リセット受入 fixture

仕様根拠は docs/40 §7、§8.5。課題の基準は `main@89f94d3`。期待値は
`tests/fixtures/clock_reset_acceptance_319.json` に固定し、実装の出力から生成しない。
試験コードは `tests/unit/test_clock_reset_acceptance_319.py` と
`tests/clock_reset_acceptance_319.test.mjs`。

| ID | 正常・故障の確認 |
| --- | --- |
| AT-01 / D01 | 同周波数の明示 async と関係未記述 |
| AT-02 / D02 | 3 段一致と 3/2 段不一致、いずれも安全性は未証明 |
| AT-03 | Gray 構造と multi-bit 独立同期 |
| AT-04 / D04 | A/B の解除完了、B 停止中の待機、B 未観測 |
| AT-05 | 別 sink と共有 sink |
| AT-06 | CDC/STA 証跡の一致と snapshot/mode 不一致 |
| AT-07 / D05 | 有効、期限境界、profile/mode と semantic digest/版の不一致 |
| AT-08 / AT-09 | 行選択、原文/RTL ジャンプ通知、再選択、別 domain の cycle 分離 |
| D03 | pulse 幅記述と未記述 |

Windows、Python 3.10.9、Node v24.18.0、実行時 HEAD `f56b19ab9816b19879066db71ffea3185e0a49bc`。
`python -m unittest discover -s tests/unit -p test_clock_reset_acceptance_319.py -v`
は 9 件成功。pytest は環境に未導入。全体試験は実施していない。

画面試験は DOM 代替によるイベント通知と再選択の確認で、実ブラウザでの
原文/RTL からの復帰操作や表示位置は未確認。waiver の mode と版は既存契約の
profileId と targetDigest で照合する。SDC 制約ファイル自体の解析は対象外。
独立レビュー前の受入候補であり、承認済みではない。
