# 既存設計導入・仕様復元契約 v0.48（EXT-110候補）
## 1. 範囲
13/16/84/93を統合する導入workflow。既存資産を変更しない。MVPはMarkdown/YAML/SV閲覧・手動リンク、M3はExcel/CSV・L3・UVM、M4はAI候補、M5はWord/PDF/HTML等。未実装形式を対応済みとしない。
## 2. Inventory
OnboardingSession {id,projectRef,baseSnapshotId,sourceRootRef,inventoryDigest,selectedProfiles,adapterVersions,revision,state}。AssetEntry {id,relativePath,byteLength,rawDigest,kind,format,disposition,reason,profileRefs}。disposition=selected/excluded/unsupported/missing/denied。探索範囲、除外glob、未走査dir、symlink、権限、外部依存を記録。root外は明示allowlistのみ。ファイルhash取得前後の変更を検出し再取得。原本read-only、任意script/macro実行禁止。巨大ファイルはstream hash、上限超過はpartial。
## 3. 構成復元
ProfileCandidateは13のtopModules/compilationUnits/orderedSources/includeDirs/defines/parameterOverrides/libraryMappings/languageMode/toolModeを使用。既存filelistの順序とmacro scopeを保存。環境変数は許可値のみ、未解決はblocked。EDAコマンド文字列をshell実行しない。top推定・define推定は候補。複数構成を混ぜない。実行時UVM factory/config/seedはrun manifestがない場合unknown。
## 4. 導入段階
inventory→profile_review→dry_run→staged→review→published。各資産の処理状態はqueued/running/parsed/partial/unsupported/failed/blocked/canceled。stageは正本と分離。公開はsnapshot CAS、原本digest再照合、明示承認、journalによる原子的切替。部分公開は対象範囲と残件を明示し完全導入扱いしない。中断後は同一digestの処理だけ再利用。再importは同一source locator+digest+adapter/mapping/profileで冪等、異digestは新revision候補。既存承認を自動上書きしない。
## 5. 仕様復元
RecoveryCandidate {id,origin,sourceRefs,profileId,parseLevel,scopeDigest,statement,limitations,matchedRequirementRefs,reviewState}。origin=document_extraction/rtl_observation/verification_observation/evidence_observation/design_proposal。既存規範文の抽出とRTL観測、テスト期待、実行結果を分離。文書の原文span、RTLのguard/effect/phase、UVM刺激とchecker、SVA前件/後件/disable、ログのrun/metricを保存。RTLやcheckerの動作を正しい仕様と仮定しない。設計理由は未確認ならunknown。仕様復元案の採用は既存proposal/Reviewを通す。既存要求IDの重複は名前空間と対応候補を提示し無断改番しない。
## 6. 照合
既存要求→RTL→検証義務→パタン→checkpoint→実行証跡を多対多で接続。v0.45の双方向比較を再利用。テスト名一致のみでverified_byを承認しない。Excel PASSやログの成功文字列はrun/snapshot/profile/checkpointの対応がなければunverified。SVA vacuityと実行成功を区別。暗号化IPはblackbox、L1はL3と表示しない。旧版証跡は履歴。原文なしの仕様候補は復元候補のまま。
## 7. UI
Import Wizard: root選択→資産一覧/除外理由→構成確認→adapter能力→dry-run差分→レビュー→公開。原文と復元候補の左右比較、根拠jump、未解決構成/未解析範囲を表示。既存IDと新規候補を並べる。導入後も原本の編集は別操作。CLI候補 ael import plan/preview/status、既存snapshot/proposal APIを再利用。正式schema/API/DDL未確定。
## 8. 完了条件
inventoryの既知範囲の全資産に処理結果、構成別解析範囲、未解決参照、候補/承認、証跡照合を別集計。未知の資産総数はnull、0件を100%にしない。公開済みと仕様復元完了を区別。全設計意図の復元保証なし。外部送信OFF既定、87/97に従う。
## 9. 受入
原本不変、重複import、変更中ファイル、構成混在、未対応形式、部分導入、旧証跡、ID衝突、AI自動採用拒否を確認。実adapter/EDA/独立gold未実施。
