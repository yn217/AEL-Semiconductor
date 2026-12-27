# v0.99j 実行証跡Manifest詳細契約（候補）

前提: [実行証跡管理](../../docs/contract-test-execution-evidence.md)、[隔離実行](contract-harness-isolated-execution-contract.md)、[計画検査](contract-runner-plan-validation-contract.md)。[候補Schema](../../contracts/schemas/contract-execution-manifest-candidate.schema.json)は確定済み実行記録の構造を規定する。既存正式契約を置換しない。

## 1. レコード境界
Runは計画単位、Attemptはrunnerの一回の試行。runIdは再試行で共通、attemptIdは新規発行。実行中の可変状態は作業DB、確定記録はimmutable Manifest、公開状態は別index、判定は別CaseResultとする。ManifestにPASSや製品受入を格納しない。v0.99hのstdoutDigest/stderrDigest/artifactDigestsはartifactsのroleとsha256へ正規化する候補。旧記録の欠落値を捏造して移行しない。

## 2. 識別・入力固定
baselineCommitとrunnerBlobは現行Git SHA-1形式。planDigest、inputManifestDigest、environmentDigest、oracleDigestはSHA-256。各digestは対象の保存済みbytesへ解決可能であること。oracle未確定はnullであり正式case判定不可。実行条件にはargv、cwd、timeout、seedを保存する。seed非適用はnull。argv/cwdは機密値を含まない論理表現を保存し、実行環境への解決規則はenvironment manifestに固定する。

## 3. 正規化と完全性
JSONはUTF-8、重複キー禁止、RFC 8785 JCSを候補正規化方式とする。整数は安全整数範囲、非有限数禁止、Unicode正規化を暗黙実行しない。manifestDigestを除いたオブジェクトをcanonical化してSHA-256を計算する。配列順はargvを維持、artifactsはartifactIdの昇順を必須とする。artifactは原本bytesをhashし、改行変換を行わない。hash一致は改変検知であって発行者の認証ではない。

## 4. 状態整合
normal_exitはcompletedかつexitCode=0、nonzero_exitはcompletedかつ非zero。timeout/cancelled/infra_error/abandonedは対応するexecutionStatusを要求。output_limitはinfra_errorかつtruncated=true。blockedはstartedAt、durationMs、exitCodeがnull。その他の異常は起動有無に応じnullを許容するがstartedAtとdurationMsの有無を一致させる。endedAtは記録確定時刻ではなく終了観測時刻。durationMsはmonotonic clock計測値とし壁時計差から算出しない。壁時計逆転は診断を保持し正式適格性を保留する。
qualifiedは承認済み隔離profile、依存閉包、環境固定の外部検査を必須とする。investigationからqualifiedへの書換は禁止。再実行を要求する。

## 5. 成果物
artifactIdはattempt内一意。stdout/stderrは起動済みなら各1件、空出力も0 bytesとして保存。case_resultsは最大1件。欠損は完全性エラー。complete=falseまたはtruncated=trueは正式PASSの根拠にしない。原本とマスク済みログは別ID・別digestとし、派生関係は別メタデータで記録する。restricted原本へのアクセスは認可検査を必須とする。公開indexはartifactIdを保存先へ解決し、ユーザー入力pathを直接開かない。

## 6. 確定・復旧
artifact書込→flush→digest照合→manifest書込→seal→公開CASの順。sealは内容固定、公開は別状態。未sealの残骸はabandonedとして回収し、取得済み証拠を別の回収記録へ保存する。公開競合でmanifestを修正しない。実ファイル永続化・OS障害耐性は別試験で確認する。

## 7. Workbenchへの接続
要求ID→受入ID→caseId→attemptId→artifactIdの型付き参照を用いる。選択したcaseから仕様原文・RTL・検証パタン・期待値・実測値・生ログへ移動できること。左右比較と関連線を維持し、証跡詳細は右または下ドックへ表示する。実行状態、判定、鮮度、証跡完全性を別ラベルとし、過去snapshotのPASSを現在のPASSに置換しない。AI説明は別レコードとし原本や判定を変更しない。

## 8. 固定受入候補
| ID | 条件 | 期待 |
|---|---|---|
| MAN-01 | 正常終了、空stdout | 0 bytesのartifactを保持 |
| MAN-02 | exit 0、caseなし | 実行完了のみ |
| MAN-03 | nonzeroとexit 0 | 拒否 |
| MAN-04 | blockedに開始時刻 | 拒否 |
| MAN-05 | artifact ID重複 | 拒否 |
| MAN-06 | stdout二重登録 | 拒否 |
| MAN-07 | 起動済みstderr欠落 | 不適格 |
| MAN-08 | 原本1 byte変更 | digest不一致 |
| MAN-09 | JSONキー順変更 | 同一canonical digest |
| MAN-10 | argv順変更 | 異なるdigest |
| MAN-11 | JSON重複キー | 拒否 |
| MAN-12 | 出力打切り | 正式PASS不可 |
| MAN-13 | oracle未確定 | case正式判定不可 |
| MAN-14 | 隔離未承認 | qualified拒否 |
| MAN-15 | 調査記録の昇格 | 書換拒否 |
| MAN-16 | 再試行 | 新attempt、旧記録維持 |
| MAN-17 | 公開CAS競合 | seal維持、公開保留 |
| MAN-18 | マスク済みログ | 原本と別digest |
| MAN-19 | snapshot変更 | 旧証跡は履歴表示 |
| MAN-20 | 壁時計逆転 | 診断保持、適格性保留 |

## 9. 残作業
候補Schemaの実検証、JCS固定vector、意味検査器、input/environment manifestの個別schema、独立CaseResult/oracle契約、実行worker、永続化障害試験。今回20件は未実行。JCS採用は候補判断で正式承認なし。製品受入・G0〜G7・正式凍結状態は非変更。
