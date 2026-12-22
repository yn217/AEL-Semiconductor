# 複数RTLファイルの比較操作

対象は #135、AT-003、UIA-03、UIA-04。製品コード基準 `b307ab9`、Windows、ChatGPT 内蔵ブラウザ、`default` profile。手動操作の観察記録。独立受入は未実施。

`tests/multi_file_fixture.py` が同期FIFOのコピーに130個の非連続範囲を追加する。候補リンクは未承認のまま使用した。snapshot は `51d4e2305fd048b15bdff45c7612be5c67b6300c5f48685b57b5b31231d379f3`。

|操作|観察結果|
|---|---|
|REQ-FIFO-001 を選択|134範囲、直接・候補・implementation を表示|
|先頭リンクを選択|rtl/extra.sv L2、選択要求は維持|
|次の関連範囲|同ファイル L4、2/134、要求は維持|
|先頭の理由を開く|TR-EXTRA、implementation、proposed、理由「fixture」|
|次ページから134番を選択|rtl/sync_fifo.sv L51、要求は維持|
|134番の理由を開く|TR-RTL-001、implementation、proposed、候補範囲の理由を表示|
|前ページに戻り先頭リンクを選択|rtl/extra.sv L2、要求は維持|

再現用に新しいディレクトリを指定して `python tests/multi_file_fixture.py <new-directory>` を実行し、`python sael.py --project <new-directory> serve --no-open --port 18978` で起動する。ブラウザでローカルの18978番を開く。

全134件の順序と逆順は `python -m unittest discover -s tests -p test_multi_file_ranges_http.py` で別途確認した。ブラウザでは上記の代表位置を確認した。承認済みリンク、ピン留め、独立レビューの受入はこの記録の対象外。
