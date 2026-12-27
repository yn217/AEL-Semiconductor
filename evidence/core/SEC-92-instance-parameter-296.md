# #296 92章 §8.3 Instance・Parameter

既存の frontend と `elaborated_design.from_result` を再利用する読取専用候補 `src/sael/core/instance_parameter_preview.py` を追加。snapshot/profile を照合し、ポート幅は元の宣言式と正の解決値がそろう場合にのみ確定値として返す。構造化 ID、定義参照、parameter binding、非選択枝は既存処理を利用する。

## 実行

Windows / Python 3.10.9 / pyslang 11.0.0、基準 HEAD `8220c182a5bc53474a5fe6f0e891cc295284ae13`。隔離 SystemVerilog fixture は W=4 の定義を W=8 で上書きし、非選択 generate を含む。

| コマンド | 結果 |
| --- | --- |
| `python -m unittest discover -s tests/unit -p test_instance_parameter_preview.py -v` | 2件成功。実frontendで幅8と元式、override、定義とinstanceの区別、非選択枝を確認。式欠落・異版を未確定として確認 |
| `python -m unittest discover -s tests/unit -p test_elaborated_design_frontend.py` | 14件成功。既存frontend関連回帰 |

frontend が採用元を明示できない localparam/defparam は推測で derived にしない。元の frontend 出力にない幅式・採用元は復元しない。正式 schema、実プロジェクトへの公開、独立受入は未実施。
