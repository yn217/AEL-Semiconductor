# 関連リンクのページ切替

`python -B tests/browser_link_paging_focus.py --screenshots evidence/browser/link-paging-focus`
で Edge の headless ブラウザを使用する。同期 FIFO の一時コピーに同じ範囲を指す
合成アンカーを105件追加し、100件を超える関連リンクをキーボードで往復する。
ページ切替後のフォーカスとライト・ダーク表示を記録する。
合成アンカーはページング検証用であり、独立した設計根拠ではない。
