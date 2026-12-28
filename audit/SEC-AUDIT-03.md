# SEC-AUDIT-03 照合結果(SEC-009〜013 AI実行ハーネス)

対象: イシュー #636。方法は静的読取のみです。テストと再現実行は**未実行**です。
ファイルはリポジトリ直下にあります。

## 総括
- イシュー本文の記述の大半はコードと一致しました。
- **SEC-012 の「重大な設計差」は、この作業ツリーでは不一致でした。**
  - 本文は、`validate_requirement_response` が `unprocessedRanges: []` を固定で返すと述べています。
  - 実際には未報告 range を計算して返しています(task_router.py:2732-2740)。
  - A/B/C を割り当て、A だけに候補がある回答では、B/C が `unprocessedRanges` に入り、status は `incomplete_search` になります。
  - ただし再現テストは未実行で、読取による判断です。
  - 本文の blob(cfe087d…)と行数(2780行)は、現在の task_router.py と異なる可能性があります。task_router.py は 3700 行超あります。
  - 本文が別版を見た可能性は、blob の hash を未確認のため未確定です。
- 残る SEC-012 の弱点は次の2点です(task_router.py:2732)。
  - 網羅性の単位が range です。range 内の個別義務(Obligation)は追跡していません。
  - range に候補が1件あれば処理済み扱いになります。
- その他の追加項目は、コード上にいずれも存在しません。
  - 義務集合 E/R/V/A
  - 実行台帳
  - lease/fencing
  - token 予算
  - JSONL
  - strict parser
  - Obligation ID / Pass ID / Assignment Manifest
  - 意味境界 planner
  - NO_REQUIREMENT 記録

## SEC-009 タスク自動分割: PARTIAL(本文どおり)
- `prepare_requirement_task`(task_router.py:2590)は既定 `max_slice_bytes=128*1024` です(2591)。
- `source_context_slices`(task_router.py:1249)は既定 256KiB で、`sampled_source_context_slices`(task_router.py:370)は 128KiB です。
- `TaskRouter`(task_router.py:1023)は、割当不能時に `incomplete_search` と未割当 slices を返します(1079, 1096, 1202)。
- RTL の `MAX_RTL_PLAN_RANGES = 1_000_000`(task_router.py:52)があります。
- 意味境界(章・節・表)の planner、Primary/Supplementary 区別、親子 lineage は未確認で、該当するコードを見つけられませんでした。

## SEC-010 Token 予算: PARTIAL(本文どおり)
- `max_output_tokens=12000`(providers.py:269)、`timeout_seconds=120`(providers.py:268)、`max_retries`(providers.py:273)があります。
- `max_input_bytes` の dataclass 既定は 850_000(providers.py:271)です。設定読込の既定は `maxInputBytes` 1_000_000(providers.py:425)です。本文は後者のみを記載しています。
- 送信前にバイト数を検査しています(providers.py:356-357)。
- `MAX_OUTPUT_BYTES = 2MiB`(providers.py:16)があります。
- token 単位、tokenizer、reserve、未知使用量の管理は見つかりませんでした。
- Golden/Mutation 比較は未実行です。

## SEC-011 永続実行台帳: REUSABLE/UNCHECKED
- `project_write_lock.py` は msvcrt(Windows、20-29行)と fcntl.flock(Linux、33-39行)の非blocking排他です。
- partition cache の SQLite は読取箇所のみ確認しました(task_router.py:189, 1554, 1738, 2056)。checksum や容量上限の詳細は未確認です。
- `checkpoint_evidence.py` の中身は未精読です。
- Task/Attempt/lease/fencing/RawResponse を保持する台帳は見つかりませんでした。
- Windows 以外の実行は未実行です。

## SEC-012 出力打ち切り・処理省略: 本文の重大指摘は不一致、別の弱点あり
- provider 側の検査は本文どおりです。
  - status 200、HTTPS origin 維持(providers.py:377-384)
  - 2MiB 超過の拒否(providers.py:385-389)
  - `status != "completed"` の拒否(providers.py:392-393)
- validate 側の envelope 検査は本文どおりです。
  - 候補最大 100、unresolved 最大 500(task_router.py:2678-2679)
  - unresolved の rangeId 検査と重複拒否(2683-2689)
  - 引用の完全一致検査(2708-2713)
- 未報告 range の検出は、上記の総括に書いたとおりです(task_router.py:2732-2740)。
- 100件上限は例外で拒否する実装です。残件の再分割は行いません(task_router.py:2678)。
- `pattern_obligation_coverage`(task_router.py:2578)は存在します。中身は未精読です。
- P0 回帰試験(A のみ回答)は、既存の試験を未確認で、新規試験も書いていません。

## SEC-013 構造化出力契約: PARTIAL(本文どおり)
- strict JSON Schema 要求(providers.py:366-367)があります。
- 候補の鍵集合を厳密比較しています(task_router.py:2696-2698)。
- `model_loader.validate` を Requirement と Anchor に実行しています(task_router.py:2730)。
- draft ID は `uuid4` です(task_router.py:2714)。再実行しても同じ ID にならないので、冪等キーにはなりません。
- `json.loads` に `object_pairs_hook` と `parse_constant` の指定がありません(providers.py:391, 397)。duplicate key と NaN は拒否されません。
- MCP は `MAX_MESSAGE` 1MiB(sael_mcp.py:12, 127-130)と `Draft202012Validator`(sael_mcp.py:50-53)を持ちます。tool 数が5つかどうかは未確認です。

## 受入試験
本文の試験項目は一つも実行していません。

## 仕様との矛盾
docs/ は変更していません。矛盾の報告は、上記 SEC-012 の本文との不一致のみです。

## 現行実装との再照合

以下はコードと試験ファイルの静的照合であり、この監査で受入試験は再実行していない。

| 要求 | 実装と証跡 | 未確認の受入 |
| --- | --- | --- |
| SEC-009 | [ai_task_planner.py](../src/sael/ai/ai_task_planner.py) の境界解決、割当検査、再分割。commit `d169d20c` は長い継続鎖を反復処理。[test_planner_boundary_depth.py](../tests/unit/test_planner_boundary_depth.py)、[test_ai_task_planner.py](../tests/unit/test_ai_task_planner.py) | 実 provider の入力制約と意味境界を含む大規模割当、権限拒否時の残件維持は未確認。 |
| SEC-010 | [token_budget.py](../src/sael/core/token_budget.py) の予算・校正・再分割。commit `3dac70e5` は不正な見積値と補正係数を拒否。[test_token_budget_integrity.py](../tests/unit/test_token_budget_integrity.py) | 実モデルの使用量と推定の一致、品質比較、未知使用量での運用は未確認。 |
| SEC-011 | [run_ledger.py](../src/sael/verification/run_ledger.py)、[retry_workbench.py](../src/sael/ai/retry_workbench.py)。commit `016d5ab3` は replay fencing と復旧証跡を強化。[test_run_ledger_recovery_receipts.py](../tests/unit/test_run_ledger_recovery_receipts.py)、[test_retry_workbench.py](../tests/unit/test_retry_workbench.py) | 実プロセス kill、同時 lease、disk full、外部手動 handoff を含む障害受入は未確認。 |
| SEC-012 | [output_completeness.py](../src/sael/ai/output_completeness.py) の期待義務と返却の照合、診断保持。commit `088dce64`。[test_output_completeness.py](../tests/unit/test_output_completeness.py)、[output_diagnostics_view.test.mjs](../tests/output_diagnostics_view.test.mjs) | 実 provider の切断・部分応答・再送から人手判定までの連続受入は未確認。 |
| SEC-013 | [ai_structured_output.py](../src/sael/ai/ai_structured_output.py) の strict parse、義務・範囲検査。commit `91fd3ce8` は範囲外 unprocessed を拒否。[test_structured_range_integrity.py](../tests/unit/test_structured_range_integrity.py)、[test_ai_structured_output.py](../tests/unit/test_ai_structured_output.py) | 実 provider JSONL 切断、raw 証跡の復旧、旧 API との全経路互換は未確認。 |

コードの存在と単体試験の所在を確認した。受入全体の VERIFIED 判定は保留する。
