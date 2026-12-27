# #369 アドレス空間受入試験

基準作業 HEAD `be28f855`。docs/50 §7、§9.5 と既存の隔離 fixture を使用します。ADDR-D01〜D05 と AT-01〜05 の独立 oracle 試験は `tests/acceptance/test_address_space_acceptance.py` にあります。

AT-04 の期待失敗指定を除去し、実 Viewer のイベント処理で明示アンカーへの移動と元の行への復帰を試験します。参照が複数ある場合も個別に選択でき、版変更後は復帰を拒否します。

```text
python -m unittest discover -s tests/acceptance -p test_address_space_acceptance.py -k test_gui_bidirectional_navigation_between_source_and_rtl_pattern -v
```

Windows、Python 3.10、Node.js で対象 1 件成功。pytest は未導入のため unittest を使用しました。DOM は隔離したテスト実装で、実ブラウザ E2E と実ファイルの RTL/パタン対応付けは未確認です。独立レビュー前の受入完了を意味しません。
