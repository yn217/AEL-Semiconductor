# STR-10 機械可読Schema候補 draft 1
既存record.schema.json (2020-12、19 defs)を維持。追加schemaは派生/交換型6種の限定初稿。正本書込に利用禁止。STR-09 C02/C03/C04/C06/C07を反映。
## 型境界
semantic_atom、rtl_fragment、rtl_dependency、trace_candidate、ai_review_response、semantic_impact。snapshot内IDは永続trace IDでない。IDは候補用opaque文字列、既存requirement IDの検査は既存schemaと参照検査で行う。hashは小文字SHA256 hex。整数はJS安全整数以内。未知property拒否。AI回答はrequestに紐付け、承認状態を含めない。
## 二段検査
JSON Schemaで型、必須、enum、範囲、追加属性を検査。CoreでbyteStart<byteEnd<=原文長、digest、UTF8境界、snapshot/profile、型付き参照、循環、role集合、feature名一意、重み再計算、request/引用一致を検査。JSON重複keyはparse前に拒否。schema合格を意味整合や承認としない。
## 形式試験
固定vector8件（正常2、異常6）を登録。未実行。意味試験候補: S01 逆span、S02 原文超過、S03 UTF8途中、S04 digest不一致、S05 別snapshot、S06 別profile、S07 未知symbol、S08 型不一致、S09 feature重複、S10 score不一致、S11 架空引用、S12 stale request、S13 AND欠落、S14 OR混合、S15 重複key、S16 正本書込拒否。
## 残件
完全IR（式/時間/条件/型）、symbol/process/access、用語辞書、AI request、候補束、変更集合、作業状態のschemaは後続補完。impactの対象型は現draftではfragment/symbol/processに限定し要求/検証証跡は未対応。正式schema/API/DDL変更なし。独立レビューとvalidator実行未済。STR-11はこの限定範囲を明示してAPI候補を設計する。
