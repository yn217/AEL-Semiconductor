# v0.99k.1 ビット比較詳細契約（候補）
[Oracle基本契約](contract-independent-oracle-comparison.md)の具体化。[固定vector](../../tests/readiness/oracle-comparison-vectors-v099k.json)24件を登録する。

## 入力
widthは正整数、bit列はMSB左、LSB右、文字数=width。空白、接頭辞、underscore、小文字x/zは暗黙変換せず拒否。EXACT_BITS/SIGNED_EQ/UNSIGNED_EQは0/1のみ、FOUR_STATEは0/1/X/Z。MASKED_BITSは今回2値operand限定、maskは同幅2値。4値mask比較は別拡張候補。幅上限は実装資源profileで明示し、超過はERROR。整数は任意精度としJS Numberへの暗黙変換禁止。
## 比較
EXACT_BITSは文字列一致。SIGNED_EQはMSB=1ならunsigned値から2^widthを減算。UNSIGNED_EQは非負整数。いずれも同幅のみ。FOUR_STATEは各文字完全一致。MASKED_BITSはmask=1の位置のみ比較、全0はUNKNOWN/EMPTY_MASK。mask=0の位置もoperand型検査を行う。
## 診断順
INVALID_WIDTH → WIDTH_MISMATCH → INVALID_OPERAND → MASK_WIDTH → INVALID_MASK → EMPTY_MASK → VALUE_MISMATCH。入力異常はERROR、比較可能な不一致はFAIL。差分位置はLSB=0、昇順、重複なし。mask除外位置は差分に含めない。差分上限による省略時は総件数とtruncatedを別記録。
## 実行と表示
vectorの期待verdict/diagnosticは固定し、比較器から生成しない。caseId集合の欠落・重複・未知を拒否。GUIは期待値と実測値を同じbit位置で並べ、差分、mask除外、X/Zを区別。仕様未定義の期待値を0で補完しない。
## 残件
24件は120件計画の部分集合候補（幅・符号12件、4値・mask12件）。unsigned専用、巨大幅、差分位置、複合異常優先順位の追加試験が必要で、分類完了とはしない。参照比較器、Schema、独立レビュー、実行は未済。正式契約・製品受入は非変更。
