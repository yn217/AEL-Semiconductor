# EXT-156 / #275 AI判断読取シェル候補

既存 `ai-review-dock.mjs` は判断一覧に加え質問や別実行画面への導線を持つ。専用候補 `viewer/features/ai-review/ai-judgment-read-shell.mjs` は既存の判断一覧と配置判定を再利用し、判断・根拠の読取表示に限定した。比較本文の DOM は維持し、右配置が幅不足なら下に戻す。外部通信、チャット、承認操作は追加しない。

固定入力は snapshot `s1`、profile `p1`、要求 `R1`。別 snapshot・別要求を除外し、不正な入力型を拒否する。右・下の移動と比較本文保持、幅不足時の配置を DOM テスト用の小さな代替実装で確認した。

Windows 10、Node v24.18.0 で `node --test tests/ai-judgment-read-shell.test.mjs` を実行し、2件成功した。

製品への接続は未実施。実ブラウザでの寸法・スクロール・アクセシビリティ・権限の独立確認と採否判断が残る。EXT-157〜160 は対象外。正式契約と共有ファイルは変更していない。
