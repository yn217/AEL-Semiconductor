# REM-046 Diagram Harness/Editor 契約スパイクの記録

区分: 製品の一部は `diagram.py`（SVG読み取り、要素IDのマッピング、target解決）。`tests/contracts/check_diagram_editor_roundtrip.py` は読み取り専用の固定mockによる契約候補（未採用）であり、実Diagram Harness/Editorの仕様・正式採用・独立受入ではない。

## 対象版と入出力

- 対象: 本記録作成時点の作業ツリー（`gap2/b`）。`diagram.py` の `target`、`resolve_targets`、`links`、`element_mapping`。
- 入力 target: `diagramId`、`viewId`、`elementId`、`revision`、`contentHash`。
- 出力の状態: `resolved`（現行の版とハッシュが一致し、要素IDが存在）、`versionMismatch`（旧revisionまたはハッシュ不一致、stale）、`foreignDiagram`（別図面または別view）、`missing`（存在しない要素ID）。
- 削除された要素は `missing` に分離し、当該要素への関連取得を空にする。有効な関連は残す。

## 再現コマンド

```powershell
python -m unittest discover -s tests/contracts -p check_diagram_editor_roundtrip.py
```

## 実行結果

- 4件、すべて OK（正常系の往復と、版不一致・別図面・存在しない要素の異常系を含む）。

## 未対応範囲

- 実Diagram Harness/Editorとの選択往復と相互運用（未実施）。
- 選択API（`revealElements`、`selectElements`、`getSelection`、`getElementMetadata`、`getCapabilities`）の製品側アダプター（現状は試験内mockのみ）。
- 階層移動時の候補再解決（未実装。仕様の判断が必要）。
- 契約案のメタデータ（`schemaVersion`、`rendererVersion`、`availableViews`、`kind`、`parentId`、`connectedEndpoints` など）の定義と試験（未実装。仕様の判断が必要）。
- definition/instance リンクと階層表示（VIS-AT-02、未実装）。
- 比較ビュー（階層ナビゲーション、件数と一覧、モード切替、netからの移動）（未実装）。
- ブラウザでの実操作確認、別OSでの確認、独立レビュー（未実施）。
