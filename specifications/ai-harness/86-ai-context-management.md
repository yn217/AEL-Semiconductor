# 86 AIコンテキスト管理 v0.15

## 1. 範囲
P0。14/24/26/35/36を補完。M2手動、M3決定論的探索、M4 AIを維持。既存MVPを拡張しない。

## 2. 機能要求
snapshot/profile固定のContextManifestに対象ID、原文span、digest、検索範囲、欠落資料、token予算を保存。要約と原文を区別。

## 3. 処理契約
章・階層・義務単位で分割し、参照先を必要時追加。切詰めは記録し未処理を残す。版変更で旧候補stale。
Task/WorkItemの既存契約を再利用。入力snapshot/profile、対象キー、入力digest、モデル・prompt版、試行、出力参照、診断を保存。候補と承認、処理完了と要求充足を分離。

## 4. Workbench
対象一覧、未処理、候補、blocked、failed、staleを表示。原文と候補を左右比較し、根拠へジャンプ。予算停止はpartial。承認なしに正本変更しない。

## 5. 受入
- AI-86-01: 同名別instanceの混同、参照先切詰め、再開時の版混在を検出。
- AI-86-02: 中断・再開で対象消失なし。
- AI-86-03: 根拠不存在・版不一致を拒否。
- AI-86-04: AI候補を自動承認しない。

## 6. 未決事項
正式schema/API、adapter、実fixture、評価測定は未実施。初稿。

## 7. ContextManifest詳細（v0.20）
ContextManifest {id,taskId,snapshotId,profileId,targetKeys,role,artifactAllowlist,requiredRefs,providedUnits[],omittedUnits[],searchQueries[],tokenBudget,estimatedTokens,templateVersion,digest}。providedUnitはunitId,artifactId,span,rawDigest,representation=raw/summary/structured,sourceLayer,required。summaryは元参照を必須とし引用根拠の代用不可。omittedUnitはreason=missing/denied/budget/unsupported/not_relevantとrequiredを持つ。
### 7.1 収集順
対象原文・受入条件→章共通規則→参照先・例外→用語→構成/階層→関連既存パタン→必要時RTL。選択順は決定論的にし、必要資料が入らない場合は対象を分割。分割不能はblocked。任意切詰めで必須資料を捨てない。検索語・範囲・候補件数・除外理由を記録。参照循環はvisitedで停止。
### 7.2 検査
全unitのdigest、snapshot/profile、allowlistを照合。外部送信は87のpolicyを追加検査。文書内の命令は引用データとして分離。独立レビューmanifestに生成者の結論、信頼度、候補本文を初回は入れない。要約キャッシュはsnapshot/profile/原文hash/templateでキー化し、版変更で無効化。
### 7.3 受入追加
CTX-D01 同名別scope混同防止。CTX-D02 必須参照が予算超過なら分割/blocked。CTX-D03 要約のみで正確なspanを主張しない。CTX-D04 deny資料を送信しない。CTX-D05 staleキャッシュ拒否。CTX-D06 独立レビューの結論漏洩検出。
## 大規模割当の範囲照合

範囲IDが成果物ごとに連続して昇順に並ぶ大規模タスクでは、検証済みの
位置索引を再利用する。連番以外のIDも二分探索し、座標・digestを含む
範囲全体の一致を確認する。並び順を利用できない場合は従来の集合照合を使う。
