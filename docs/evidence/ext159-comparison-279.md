# EXT-159 / #279 複数AI判断比較候補

Windows / Node v24。既存比較器を利用し、snapshot/profile/要求/対象/
入力digest/instanceを表示モデルに保持する。異版を別群とし、モデルID重複や
不明な範囲は未知とする。根拠共有の差、結論一致・不一致・未知を固定入力で確認。

```powershell
node tests/ext159_judgment_comparison_preview.test.mjs
```

成功。多数決、承認、外部AI実行は行わない。実ブラウザ統合と独立受入は未実施。
採用範囲と権限は #108 で判断する。
