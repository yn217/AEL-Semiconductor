# AEL 互換性の調査

2026-12-18 に公開資料を確認した。対象は [AEL](https://ael.sh/docs/) の [スキーマ](https://ael.sh/docs/reference/schema) と [公開リポジトリ](https://github.com/0xff-ai/ael)。公開リポジトリの表示ライセンスは Apache-2.0。個別ファイルを取り込む場合は配布物の LICENSE と NOTICE を確認する。

## データモデルの対応案

AEL は KCL の型と参照を使用する。本プロジェクトの正本は `schemas/record.schema.json` と原文ファイルである。以下は意味上の対応候補で、構文や `ael check` の互換性を保証しない。

| AEL 種別 | SAEL の対応 | 留意点 |
|---|---|---|
| Requirement | Requirement | ID、適用 profile、原文アンカーを保持する |
| Component | Component | 階層と RTL モジュールの対応を確認する |
| Interface | Component の拡張情報 | ポート方向、幅、プロトコルは別途保持する |
| Invariant | Requirement と VerificationObligation | 要求と検証義務を分け、成立を実行済みとみなさない |
| State / Operation | RTL の状態・操作と検証パタン | AEL の所有関係を保持するには型の追加が必要 |
| Config | profile と parameter | ConfigGate の値集合と elaboration 条件は同一ではない |
| Constraint / Measure | 対応型の追加が必要 | 単位、比較演算子、測定条件を保存する |
| Flow / Decision / Tradeoff / Assumption | 対応型の追加が必要 | 根拠と参照を失う変換は拒否する |

`impl.Bind` のファイル・シンボル参照は Trace と Anchor に近い。SAEL のレビュー、複数範囲、証跡の鮮度と AEL のコードバインドは同じ状態を表さない。相互変換時に承認や PASS を推定しない。

## 実装判断

MVP は既存の JSON Schema と原文を使用する。KCL の評価、`.ael/` の読み書き、`ael.lock` の更新は未実装。互換アダプターを追加する際は AEL と KCL の版を固定し、読み取り専用の取り込みから検証する。未対応種別と参照は診断に残し、原文と出典を保持する。実際の AEL CLI による検証、往復時の情報損失試験、ライセンス確認を経て互換性を表明する。
