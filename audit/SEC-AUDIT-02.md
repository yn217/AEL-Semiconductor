# SEC-AUDIT-02 照合結果(SEC-005〜008)

対象イシュー: #635。親 #597、前工程 #634。静的な読取り照合のみ。

## 実施条件
- Bash が拒否されたため、**テストは全件未実行**(test_spec_expression / test_semiconductor_model / test_decision_table / test_decision_table_schema / test_gap_drafts / test_gap_review)。
- イシュー記載のコミットハッシュとの一致確認(git log / blob比較)は**未実行**。作業ツリーの現在内容を読んだ。
- Grep と Read のみ使用。docs/ と schemas/ は読んでおらず、仕様との照合は**未実施**。
- 関連テストファイルの中身は未読。
- 下記の「確認済み」は、現ソースを読んで確認できた範囲を指す。

## SEC-005 抽出観点ライブラリ
- 「PER-」「perspective」を含む観点基盤のコードは、全 *.py の Grep で見つからなかった。
  - ヒットは solver 系・formal 系の別用途のみ(bounded_solver.py、solver_reachability.py、formal_verification_model.py など)。
  - 判定: **UNCHECKED(未実装の可能性が高い)**。未実装の確定ではない。tests 以外のデータファイル(JSON等)は検索していない。
- `spec_expression.py:130-134` の `describe_acceptance` は、受入条件1件を条件・期待・時相に分解する。原文全体に観点を割り当てる機能ではない。判定: REUSABLE(条件解析のみ)。

## SEC-006 IP別抽出観点
確認済み:
- `semiconductor_model.py:51-119` `evaluate_width`
  - Python `ast` を使い、評価できる節点を限定している。
  - 対応: 整数定数、パラメータ名、単項 +/-、加減乗除剰余、`clog2`、`ceil_div`、`min`/`max`。
  - それ以外は LNG-008 で拒否する。`eval` は使っていない。
  - 上限: 256文字(:54)、128 node と depth 24(:66)。
  - 結果が正の整数でなければ LNG-002(:117)。
  - 除算は 0 方向への丸め。ゼロ除算は LNG-005。
- `check_component`(:122)、`compare_rtl_ports`(:226)、`compare_rtl_instance`(:273)、`validate_register_map`(:316)が存在する。内部の詳細検査は未精査。

未確認:
- 10 pack×8観点、複合IP、適用 TRUE/FALSE/UNKNOWN/CONFLICT、pack revision を示すコードは Grep で見つからなかった。判定: 未実装の可能性が高い。
- 型検査の成功はIP仕様網羅の証明にならない、という注意はイシューと同意見。

## SEC-007 最小要求分解
確認済み(`spec_expression.py`):
- `parse_condition`(:16)
  - 上限: 4096文字(:23)、256 token(:33)、depth 32(:40)。
  - 解析不能な入力は `kind='unknown'` で原文を保持する(:20-21, 86)。
  - ref と literal の `type` は `'unknown'`(:56, 67)。型推論はない。
  - 位置は UTF-8 バイトオフセット(:32)。
  - SV sized literal を扱い、x/z/? を許容、幅 0 は拒否(:57-67)。
- **イシューとの差異**: 演算子はイシュー記載より広い。
  - 追加: ビット演算 `~ & | ^`、`===`、`!==`(:8-13)。
  - 4-state の意味評価はしない。構造化するだけ。
  - イシュー本文の「&& || ! == != < <= > >=」は不完全な記述。
- `parse_expected`(:89)
  - `target = literal` のみを `observed_equality` とする。代入とは解釈しない。
  - それ以外は unknown(:107)。
- `parse_timing`(:111)
  - `pre|sample|post[idx]` のみを扱い、`according to` の参照は `unresolved` とする。
  - clock と latency は `'unknown'`(:127)。
- `describe_acceptance`(:130)
  - exceptions は `unresolved`、`reviewState='candidate'`。
  - 例外の意味解釈、優先、hold の補完はしない。保守的な境界はイシューの記述どおり。
- `decision_table.py`
  - 関数・クラスは `case_id`、`_resolve`、`gap_kind`、`DecisionTablePreview` などを確認した。
  - 最大100行、128桁、rule index、reachability unknown の詳細は未精査。

未確認・未実装の可能性が高いもの:
- 自然言語からの trigger/guard/effect/exception/priority/quantifier 抽出。
- atomic requirement と意味保存(F と G の XOR)検査。
- 判定: PARTIAL。

## SEC-008 明示・推論・導出・仕様漏れ候補
確認済み:
- `gap_review.py`
  - `GapState` は不変(:13-27)。`current_view`(:30)は revision/digest/profile が違うと `stale` にする。
  - `apply_action`(:36)は gapRef、revision、digest、profile、previousActionId を検査し、違えば `GapConflict`(:43-45)。
  - 次の場合も `GapConflict`: stale、または action id が history に既にある(:46)。
  - 理由が空なら `ValueError`(:48)。
  - `confirm` で missing_units がある場合は、`verify_review` に `limited_scope_required` を渡す(:52-53)。未承認なら state を進めない。
  - review(candidate/confirmed/rejected)と disposition を別軸にしている(:62-75)。
  - `accept_risk` は `resolved` と別の終端状態。`resolve` は `recheck` 状態からのみ。
  - `recheck`/`resolve` は現行 snapshot の evaluationDigest が必要(:86-89)。
  - `reject` は Anchor 型の反証参照が必要(:82)。
  - 永続書込の CAS は呼出側責務と明記(:40-41)。
  - 診断消失の確認(:90 以降)は未読。
- `gap_drafts.py`
  - `save`(:229)は requestId を32桁hex、expectedRevision を整数、理由を1〜2000文字で検査する(:236-237)。
  - `BEGIN IMMEDIATE`(:262)。requestId の再送は既存結果を返す(:246, 279)。
  - revision 不一致は拒否(:287)。`rebase` は明示指定。
  - append-only の実装確認、digest 検査、原本非編集は未精査。

未実装の可能性が高いもの:
- 要求 origin(EXPLICIT/DERIVED/INFERRED/ASSUMPTION/EXTERNAL/PROPOSED)と FindingKind(GAP_CANDIDATE/AMBIGUOUS/CONFLICT)の独立軸。
  - Grep では該当する分類コードが見つからなかった。
  - AI 回答の自動承認禁止の仕組みは未確認。
- 判定: PARTIAL / REUSABLE。
- 注意: 未調査範囲 ack 付き confirm(:52)は限定scopeでの確認に当たる。SEC の網羅性 Gate とは別物で、混同しない。

## 実装単位 B01〜B19 への所見
- 依存関係はイシュー記載のまま。
- 既存部品の再利用先は次のとおり。
  - B14: spec_expression。
  - B18: gap_review / gap_drafts。
  - B05: semiconductor_model の型・幅情報。
- B01〜B04、B05〜B11、B15〜B17 は既存コードが見つからなかった。ただし既存 Issue/PR/schema との照合は未実施。

## 仕様との矛盾・未達
- イシュー本文の演算子一覧と実装(ビット演算・case equality)が不一致。docs/ は変更していない。
- 受入項目(観点漏れ検出、複合IP、SAT反例など)の試験は全て未実行。
- 独立レビュー、別OS実行は未達。

## 現行実装との再照合

以下はコードと試験ファイルの静的照合であり、この監査で受入試験は再実行していない。

| 要求 | 実装と証跡 | 未確認の受入 |
| --- | --- | --- |
| SEC-005 | [extraction_perspectives.py](../src/sael/analysis/extraction_perspectives.py) と [perspective_workbench.py](../src/sael/core/perspective_workbench.py) に観点 revision と義務の引継ぎ検査。commit `c4d0892c`。[test_perspective_contract_integrity.py](../tests/unit/test_perspective_contract_integrity.py) | 実原文の全 occurrence × 観点 × Pass の期待集合と人手承認結果の照合は未確認。 |
| SEC-006 | [ip_perspective_packs.py](../src/sael/core/ip_perspective_packs.py) の pack 重複・継承循環検査。commit `638e3d4a`。[test_ip_pack_integrity.py](../tests/unit/test_ip_pack_integrity.py)、[test_ip_perspective_packs.py](../tests/unit/test_ip_perspective_packs.py) | 複合 IP の実案件における適用根拠、標準と製品仕様の優先関係、全 pack の人手承認は未確認。 |
| SEC-007 | [requirement_atoms.py](../src/sael/traceability/requirement_atoms.py) の guard AST と時相義務検査、等価性検査。commit `2fd59ea0`。[test_requirement_atom_guard_integrity.py](../tests/unit/test_requirement_atom_guard_integrity.py)、[test_requirement_atoms_ext.py](../tests/unit/test_requirement_atoms_ext.py) | 自然文の暗黙条件を補完しないこと、例外・優先・hold を含む原文対照の全件受入は未確認。 |
| SEC-008 | [requirement_origin.py](../src/sael/traceability/requirement_origin.py) の依存探索と stale 伝播。commit `b77b5d8d`。[test_origin_dependency_depth.py](../tests/unit/test_origin_dependency_depth.py) | 実仕様変更を起点とした推論・承認・下流証跡の一括失効と再審査の受入は未確認。 |

観点や推論の候補生成と承認済み要求を区別する。VERIFIED の判定には対応する受入実行証跡が必要。
