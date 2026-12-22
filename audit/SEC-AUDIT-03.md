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
