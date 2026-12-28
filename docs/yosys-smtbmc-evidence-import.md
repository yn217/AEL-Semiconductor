# Yosys SMTBMC BMC evidence import

REM-038 / #82 の製品プレビューです。既存の formal、coverage、UVM の中立 JSON 入力は引き続き利用できます。

`sael evidence normalize` に渡す JSON の formal report に `sourceFormat` を指定すると、保存済みの `yosys-smtbmc` ログを読み取ります。

```json
{
  "kind": "formal",
  "sourceFormat": "yosys-smtbmc-bmc-v1",
  "snapshotId": "SNAPSHOT_FROM_PROJECT",
  "profileId": "PROFILE_FROM_PROJECT",
  "runId": "RUN_FROM_TOOL",
  "taskRef": "TASK_FROM_PROJECT",
  "propertyRef": "PROPERTY_FROM_PROJECT",
  "mode": "bmc",
  "depth": 3,
  "provenance": "synthetic",
  "log": "##   0:00:00  Checking assertions in step 0..\n##   0:00:00  Checking assertions in step 1..\n##   0:00:00  Checking assertions in step 2..\n##   0:00:00  Status: PASSED\n"
}
```

実入力では版、run、task、property、要求深さ、取得元を実行記録から指定してください。例は合成データで、実行証跡として数えません。
`sael --project <project> evidence normalize <report.json>` で正規化結果を確認できます。

ログの全要求ステップに assertion 確認記録がある場合だけ、PASSED を有限深さの `bounded_no_cex` として扱います。失敗には assertion failure の記録が必要です。欠落・未完了は unknown です。仮定、vacuity、cover は別確認が必要です。ログのハッシュと検出範囲を出力します。
誘導、cover、他ツール形式、VCD witness の検証、独立した証明確認は未対応です。ログの真正性や property 対応はこの importer では検証しません。

仕様参照は [Yosys auxiliary programs](https://yosyshq.readthedocs.io/projects/yosys/en/latest/appendix/auxprogs.html) です。
合成 fixture の再現は `python -B -m unittest discover -s tests/unit -p test_yosys_smtbmc_report.py` です。実ツールによる独立受入は未実施です。
