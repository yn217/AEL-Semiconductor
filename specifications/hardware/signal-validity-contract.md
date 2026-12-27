# 信号有効条件・Don't Care契約 v0.49（EXT-112候補）
## 1. 範囲
33/38/39、rule-1、v0.45/46を補完。既存Expectationのliteral/expression/hold/dont_care/undefined/unknownを維持。M2手動、M3型付き評価、M4 AI候補。正式schema v1不変。
## 2. 契約
SignalValidityContract {id,revision,profileId,observableRef,domainRef,phase,bitRanges,validPredicate,obligations,sourceAnchorRefs}。obligation={id,kind,guard,expectation,sourceAnchorRefs}。kind=value/hold/knownness/forbidden_value/consumption/stability。有効条件は値の意味を限定するが、保持・reset・禁止値・副作用の義務を解除しない。bitRangesはelaborated幅内の閉区間、重複規則は33の競合判定、未指定bitを自動maskしない。条件と対象は同一profile/domain/phaseで型検査、複数edgeはTemporalContract参照。
## 3. 独立軸
validity=valid/invalid/unknown、expectationKindは既存6種、observation=known/contains_x/contains_z/mixed_xz/missing、result=pass/fail/not_applicable/unknown/not_run/stale。invalidは値比較の非適用候補でありdont_careの自動承認ではない。明示dont_careは指定条件・bit・観測義務だけを免除。undefinedは仕様未定義、unknownは未判定、0はliteral。禁止値は明示predicateで判定、禁止刺激と禁止出力を区別。
## 4. 評価
静的参照/型/幅/phase/能力検査→guard→観測→期待比較。guard falseは当該義務のみnot_applicable、unknownはunknown。値義務のguardにvalidPredicateを明示合成し、hold/resetには必要な独立guardを使用。期待値の欠落はunknown、明示dont_careは値義務not_applicable（passではない）。missing観測はunknown。4-stateのX/Zは実測値でありmaskではない。既知値要求のあるbitでX/Zを観測すればfail、既知値要求がなく比較演算の意味が未確定ならunknown。case equalityの採用は明示規則のみ。X/Zを0や任意の2-state値に変換しない。Boolへの変換はrule-1に従う。
## 5. Maskと保持
比較maskは承認済みbit単位の期待規則から導出。mask=0のbitを値比較から除いても他義務は残る。全bit除外は値義務not_applicable。幅違い、符号違い、mask範囲外は静的診断。maskは既知0/1のみ。holdはpre/postの同一bitを比較し、X/Z保持の可否は明示比較方式に従う。stall中valid=1,ready=0でもpayload安定義務を評価し、未受付を理由にmaskしない。消費禁止はconsumer側の独立義務であり値不問から推論しない。
## 6. 同期FIFO例
REQ-FIFO-008: post rd_valid=1時のみ外部データ正しさを要求。read非受理かつreset解除ではpost rd_valid=0、rd_data保持を独立評価。REQ-FIFO-005: reset edgeでrd_valid/rd_data=0、invalidでも値0の義務がある。物理memoryのclear不要はrd_dataのdont_careではない。X/Z入力はTBDのまま。REQ-FIFO-001の順序義務も残す。
## 7. 検証生成
valid×ready×reset×payload変化×mask×X/Zを条件軸にする。既知値profileとX/Z未定義profileを混同しない。valid立上り/立下り、stall、bubble、reset、無効中変化、mask境界、consumer誤消費を個別義務化。X/Z注入は承認済み環境範囲のみ、未定義なら仕様候補。検証削減は値義務非適用だけでパタン全体を削除しない。
## 8. 証跡/UI
ValidityEvaluation {contractRef,obligationRef,scopeDigest,eventRef,validity,expectationKind,observation,comparedBitRanges,status,reason,sourceRefs}。波形のinvalid区間は薄色表示しても生値/X/Zを保持。期待/実測/mask/保持義務を別列表示。Decision Tableセルから原文へ移動。集約は必須fail優先、unknown/not_run/staleは未完了、全非適用はpassにしない。正式schema/API/DDL未確定。
## 9. 受入
合成scalar判定と実RTL/4-state simulatorを区別。独立gold、実装、実行未済。
