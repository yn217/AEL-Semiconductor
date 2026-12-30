# REM-032 / AT-029 instance comparison

- 対象版 `585dbcc305ca67efa557b212518844480c453b61`
- 入力 `examples/analysis_fixture/rtl/width_instances.sv`
- 入力 SHA-256 `08a4097a8d2c31352d8cc498ae140ca4d2c3cb71bb136205079264045c291f98`
- pyslang 11.0.0、Playwright / Edge、ローカル Core/API
- 実行 `python -B tests/browser_elaboration_instances.py --evidence evidence/browser/elaboration-at029-current`
- 結果 終了コード0。明暗両テーマで同一定義の top.u8 / top.u16 とポート a の幅 8 / 16 を比較表示で確認。
- 証跡 [dark](../../evidence/browser/elaboration-at029-current/dark.png) / [light](../../evidence/browser/elaboration-at029-current/light.png)

この結果は対象フィクスチャの画面照合を示す。共通IRの正式採否と独立受入は未確定。
