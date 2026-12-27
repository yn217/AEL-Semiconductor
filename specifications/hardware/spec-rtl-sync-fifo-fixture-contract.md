# STR-13 同期FIFO固定関連評価
既存同期FIFOの仕様・RTL・SVA・project設定を取得。9ケースの候補goldを原文の一意な引用とUTF-8半開byte位置、Git blob SHAで固定。全引用の一意一致を生成時検査した。Git blob SHAはSHA256 contentDigestとは別。独立レビュー前の候補であり正式goldではない。
## 評価
F01/02受付、F03 empty、F04 write保持、F05 occupancy、F06 wrap、F07 read応答保持、F08 reset、F09順序。各requiredRolesはAND、negativeは当該役割への誤対応例であり全要求に無関係とは限らない。SVAはラベル候補で検証力の証明ではない。F09は構造部分候補で完全束評価から除外し、独立scoreboard不足を記録。F06のguardはF03/F04を参照。既存8要求の全原子を網羅していない。
## 再現
blob一致→byte sliceとquote一致→profile確認→独立2名レビュー→gold freeze→STR-07指標。変更時は別version。候補生成側にgoldを渡さない。単一IPなのでholdout一般化を主張しない。
## 変異候補
M01 !empty反転、M02 full同時readでwrite許可、M03 未受付pointer更新、M04 occupancy同時受付加算、M05 wrap境界変更、M06 reset優先変更、M07 rd_valid遅延、M08 別module同名信号。実ファイル変異・コンパイル未実施。
## 残件
原文冒頭のRTL/SVA未作成記述は現fixtureと不整合（READMEには作成済み）。今回は原文を変更せずblob固定。全原子・SHA256・SVA全式・独立gold・runner・実RTL試験は未完。

## 引用検査と指標計算

`python -B check_semantic_fixture.py tests/contracts/sync-fifo-semantic-trace-vectors.json` はcheckoutのGit blobと固定引用50範囲を照合する。引用一致は意味の正しさや独立レビューを証明しない。

`semantic_trace_metrics.py` はSTR-07の厳密一致、IoU 0.8、順位、重複、代替束を計算する部品。profile、scope、kind、roleを含む入力を要求する。固定候補からのscope/kind解決、探索器接続、独立gold、IP別評価と実測は未完。対象試験は `python -B -m unittest discover -s tests -p test_semantic_trace_metrics.py` と `python -B -m unittest discover -s tests -p test_semantic_fixture.py`。
