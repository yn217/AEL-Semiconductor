# NoC credit / packet lock 評価fixture

`specs/noc_credit.md` を仕様の正本とし、RTL(6ファイル)とsmoke benchを比較用に登録した。
REQ-NOC-001〜007の実装関連、VP-NOC-01〜11のパタンと実現箇所(smoke bench)はレビュー前の候補。
SVA(`verif/noc_credit_sva.sv`)は成果物 ART-SVA-NOC として登録し、REQ-NOC-002/004/005 に
`verified_by` を付け、アンカーは検査しているアサーション行に置いた。SVAの実行はVerilator必須で、
この登録は実行成功を示さない。REQ-NOC-007(進行性)は仮定付きformal/解析が必要で、パタンもSVAも付けていない。
実行成功を示すEvidenceRunは登録していない(smoke実行は`python tests/test_noc_credit_rtl.py`、Verilator必須)。

Workbenchには `python sael.py --project examples/noc_credit serve` で接続する。
原文を変更した場合はハッシュと範囲を再確認する。`create_draft_records.py` は名前付きdraftを上書きするため、
手動レビュー済みの編集を保護した上で意図的に再生成するときだけ実行する。
