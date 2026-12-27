# L16 Diagram エディタの版付き往復

REM-046 / AT-028 の固定 mock 契約候補を、隔離した同期 FIFO プロジェクトと実 HTTP 入口で再確認した。
実行後の HEAD は `98680ef811c5687b32ec518ee4017310f6f52dae`。環境は Windows 10、Python 3.10.9。

```powershell
python -B tests/contracts/check_diagram_editor_roundtrip.py
```

4 件成功。要素 ID の往復、旧版・別ビューの拒否、原文変更時の失効、削除要素の欠落を確認した。
図面と Artifact の非変更、および mock の書込み・再描画なしを確認した。

実 Diagram Editor との相互運用、階層移動時の再解決、独立受入は未実施。
この結果は固定 mock の契約候補の検証であり、プロトコルの正式採用を示さない。
