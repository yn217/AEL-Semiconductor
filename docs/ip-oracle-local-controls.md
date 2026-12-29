# IP Oracle ローカル対照の実行

`ip-local-v1` の候補ベクトルを確認するための補助コマンドです。仕様原文の SHA-256 を照合します。

```text
python -m sael.ai.ai_quality_ip_oracle inventory
python -m sael.ai.ai_quality_ip_oracle controls
python -m sael.ai.ai_quality_ip_oracle assess observations.json
```

`assess` の入力は `scenarioId`、`snapshotId`、`profileId`、`sourceDigest`、`observations` を持つ JSON オブジェクトです。`observations` は一次チェック、追加チェックの順の観測オブジェクト配列です。各項目名は `tests/contracts/ip-oracle-local-vectors.json` と対応します。観測値には実際に取得した値を指定してください。

終了コードは照合成功が 0、不一致が 1、未判定または入力エラーが 2 です。`controls` は候補対照の整合性を確認します。未モデル化項目と環境違反の扱いは結果内に残ります。

この経路は RTL を実行せず、観測値の出所や gold の独立承認を保証しません。構造・時系列・物理 CDC の証跡は別途必要です。
