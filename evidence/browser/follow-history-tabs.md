# C07 Follow・履歴の手動確認

- 実施環境：Windows、アプリ内蔵ブラウザー、ローカルCore/API
- 実装基準：981b8a3
- Snapshot：89fd74236af1b51da003ee82d41561330d173f5808fd65a9c48cada785538600
- 対象：#133、AT-019

## 確認結果

| 操作 | 観測結果 |
| --- | --- |
| Follow OFF で仕様と RTL を個別スクロール | 仕様を移動しても RTL は位置を維持。RTL を移動しても仕様は位置を維持 |
| Follow を ON に戻す | 両ペインの位置を維持 |
| クイック検索で REQ-FIFO-002 を選択 | 要求と URL が REQ-FIFO-002 に更新 |
| 検証表で REQ-FIFO-003-A を検索し「仕様とパタンを比較」 | 要求が REQ-FIFO-003-A、比較対象が検証パタン、URL の pattern が VP-FIFO-003-01 に更新 |
| 戻る | REQ-FIFO-002、仕様 / RTL に復元 |
| 進む | REQ-FIFO-003-A、仕様 / 検証パタンに復元 |

プロファイルは default、プロジェクトは DEMO-FIFO。仕様原文と RTL は同期 FIFO 評価データ。
タブを追加した状態の履歴復元と独立した受入レビューは今回未確認。
既存の自動確認は tests/inapp_history_probe.mjs にある。
