# #299 92章 Elaborated Design 受入証跡

SYS-92-04 の固定 oracle、再現手順、実行証跡を専用候補で保存する。既存 frontend と digest を再利用し、未実行・証跡改変・期待不一致を区別する。 [保存記録](SEC-92-acceptance-run-299.json) に入力 SV、独立期待値、出力、parser 版、digest、再現コマンドを含む。

Windows / Python 3.10.9 / pyslang 11.0.0、基準 HEAD `8220c182a5bc53474a5fe6f0e891cc295284ae13`。

| コマンド | 結果 |
| --- | --- |
| `python tools/elab92_acceptance_evidence.py --output evidence/core/SEC-92-acceptance-run-299.json` | pass。ELAB-D01 の WIDTH=8/16 と定義数1を照合 |
| `python -m unittest discover -s tests/acceptance -p test_elab92_evidence_preview.py -v` | 2件成功。保存・再読込、未実行・改変・期待不一致を確認 |
| `python -m unittest discover -s tests/acceptance -p test_elaborated_design_acceptance.py` | 43件成功。既存 ELAB-D01〜D10 / SYS-92 試験 |

再生成には未使用の出力パスを指定する。Linux 実機との今回の比較、全テスト、独立受入は未実施。契約候補ファイルは変更していない。
