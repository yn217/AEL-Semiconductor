# #335 Configuration データ型

仕様根拠は docs/44 §9.1。課題基準は `main@89f94d3`、作業時 HEAD は
`f56b19ab9816b19879066db71ffea3185e0a49bc`。

既存の `contracts/schemas/configuration-contract-candidate.schema.json` と
`check_configuration_records` が Parameter、VariantConstraint、
ConfigurationProfile、VariantResult の形と参照を検査する。
専用 `sael.core.configuration_record_catalog.configuration_catalog` は
指定 snapshot/profile の候補を抽出し、重複 ID と無効な参照を除外する。
原文 anchor の解決状態は別に返す。元データを変更せず、承認や合法性の判定を行わない。
依存式の循環と合法性評価は既存の §9.2 解析で扱う。

Windows、Python 3.10.9。候補 schema の Draft 2020-12 `check_schema` 成功。
`python -m unittest discover -s tests/unit -p test_configuration_catalog_335.py -v`
は 5 件成功。
`python -m unittest discover -s tests/unit -p test_configuration_contract_model.py -q`
は 8 件成功。全体試験は未実行。
正式 schema/API は未変更。独立レビュー前の候補。
