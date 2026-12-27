# 検証パタン同値・包含・削減詳細 v0.33（候補）
## 1. 範囲
82/88/91/v0.30–32の補足。M2手動比較、M3有限型付き解析、M4 AI候補検索。正本schemaを変更しない。検証義務、実行パタン、実行証跡は別物。削減は候補であり自動削除しない。
## 2. 比較入力
PatternComparisonInput={leftRef,rightRef,snapshotId,profileId,scopeDigest,signatureVersion,assumptionDigest,checkerSemanticsVersion}。双方の版・型・観測点を解決。Signatureは初期状態集合、刺激の順序と時点、量化（単一値/全値/存在）、資源座標とtransaction同一性、終了条件、checkpoint、義務対応を保持。乱数seedの一致は刺激集合の一致ではない。自然言語類似は検索専用。未解決の必須入力はunknown。
## 3. 判定
同一scope内で刺激集合L,Rを比較。まず合法領域と仮定の充足を確認。L∧¬R、R∧¬L、L∧Rを個別照会。両差集合UNSATかつ共通部分SATなら刺激同値候補。片差集合UNSATなら方向付き包含候補。両差SATかつ共通SATなら部分重複。共通UNSATなら別刺激。空集合は空パタン診断。timeout/unsupportedは未判定。これらは刺激の関係でありパタン全体の関係ではない。
checkpoint対応は observable identity、domain、edge、pre/sample/post、型、期待述語、適用条件、義務ID、量化を照合。期待述語の論理包含だけで検出能力包含としない。例: expected x=0 と expected x!=1 は同じではない。刺激が広くてもランダム1回の実行で全値を検証したとはみなさない。
## 4. 削減の安全条件
削除候補Pの全義務×条件×観測点×時点について残存パタンに有効な対応が必要。対応の根拠は完全一致、承認済み同値、承認済み包含と実行保証。未承認候補、stale、unknown、未実行は現行証跡の代替にしない。計画上の削減と実行済み証跡の有効性を別判定。異profile、異reset前提、異transaction、異資源、異終了条件は無断統合禁止。
MergeProposal候補={id,sourcePatternRefs,survivorRefs,scopeDigest,inputDigests,obligationMappings,unmatchedTargets,estimatedCostBefore,estimatedCostAfter,reviewRefs}。unmatchedTargets非空なら承認不可。旧IDはalias/置換関係として保存。承認時CASで版・digest・対応表を再検査。途中失敗はrollback。旧証跡を新期待へ移さない。
## 5. 最適化
固定済み義務キー集合U、候補パタンpの承認済み対応集合C(p)、正の費用w(p)を使用。必須パタンを先に固定し、未充足Uから追加カバー数/w最大のパタンを選択。同点は安定ID昇順。追加カバー0で停止し残件を返す。費用は実測実行時間または明示された計画値で、異なる単位を混ぜない。greedyは最適解保証なし。小規模では全探索/ILP比較候補。未承認対応をC(p)に含めない。削減前後の義務集合差、必須パタン、検出能力差を表示。費用改善より安全条件を優先。
## 6. 故障注入
MutationCase候補={id,baselineDigest,mutatedArtifactDigest,mutationKind,locationRef,expectedDetectionRefs,scopeDigest,reviewRefs}。仕様変異とRTL変異を別実験にする。正常対照と変異体を同一条件で実行。RTL変異例: FIFO full受理反転、empty bypass、pointer wrap欠落、rd_valid保持、reset初期化欠落、データ順序逆転。仕様変異例: 優先条件削除、保持記述欠落、境界条件反転。変異は独立fixtureに限定し正本を書き換えない。
結果は killed/survived/equivalent_candidate/invalid/timeout/not_run。killedは正常対照PASSかつ変異体で意図したcheckerがFAILした場合のみ。compile失敗をkilledにしない。正常対照FAILは実験無効。等価変異除外は独立レビュー必須。分母は承認済み有効非等価変異、未判定は別表示し完了阻止。score=killed/分母、0または未知分母はnull。削減前に検出できた変異が削減後にsurvived/unknownなら承認停止。変異集合は有限であり完全検出能力の証明ではない。
## 7. 品質表示
単一総合点で不足を隠さない。義務対応率、根拠解決率、条件分割率、観測点対応率、正常誤報率、mutation score、未処理数、実行費用を別表示。未実行はnull。88のAI precision/recallとは別指標。GUIは左右パタン比較、刺激差集合witness、checkpoint対応表、削減前後の未充足一覧、旧証跡へのリンク。API/DDLは候補設計の次工程。
## 8. 受入
固定集合のgreedy参照計算と意味試験を別登録。実solver、RTL変異実行、独立oracle、正式契約統合は未済。
