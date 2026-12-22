# パタン・SVA切替の確認

対象は #132、AT-004、AT-005。製品コード基準 `241b34b`、Windows、ChatGPT 内蔵ブラウザ、`default` profile。手動操作の観察記録であり、独立受入は未実施。

同期FIFOの `REQ-FIFO-003-A` で `VP-FIFO-003-03` の `CP-04` を選び、SVA候補 `ANC-SVA-A-FULL-SIMULTANEOUS` を開いた。切替前後の仕様ペインは `scrollTop=1270`、`scrollLeft=0`、選択文「pre[n]でfullの場合、wr_enが1でもwriteを受理しない。」で一致した。要求IDを維持し、右側は `a_full_simultaneous` を表示した。パタンへ戻ると CP-04 の選択が復元された。

`tests/inapp_workbench_server.py --missing-observation-sandbox` の隔離コピーで同じ操作を行った。CP-04 は「SVA/Checkerリンクなし」と表示し、テスト候補は残った。要求IDは維持された。原本のトレースは変更していない。

自動回帰の対応箇所は `tests/browser_acceptance_compare.py` の `check_checkpoint` と `check_missing_checkpoint`。仕様位置の比較を追加した。今回は内蔵ブラウザで操作し、Playwrightによる外部ブラウザ起動は実施していない。表示値は fixture の候補であり、実行PASSを示さない。
