# v0.95 テストデータ・独立Oracle統合契約（候補）
05/11/22/31、IP別独立Oracle、Oracleイベント実行、検証項目生成漏れ反証探索を照合。examples直下6ディレクトリ、tests/contracts、schemasのFIFO vector候補を確認。個別ファイル全数・実行結果は未監査。既存受入ID、MVP範囲、機械契約は変更しない。

## 1. 独立性
AEL自身を被評価対象とする。正解は仕様から別経路で作成し、AEL出力・DUT内部式・同一parser/solver結果を無批判に転用しない。fixture作者、oracle作者、実装担当、承認者の役割を記録。同一AIの別会話は独立人承認と同義でない。oracleの誤りも疑い、手計算固定vector、別実装、仕様原文レビューを組み合わせる。評価対象と期待値を同じPRで変更する場合は根拠差分と独立承認を要求。

## 2. 評価層
|ID|対象|独立正解|
|---|---|---|
|OR01|原文抽出|原本byte/span、表セル|
|OR02|要求分解|leaf要求、条件、期待、例外|
|OR03|RTL解析|型、階層、接続、span|
|OR04|Trace|多対多role、正負対応|
|OR05|真理値表|合法領域、期待、未定義|
|OR06|動作組合せ|event ledger、状態遷移|
|OR07|検証義務|刺激、観測、期待、phase|
|OR08|DUT機能|独立参照モデル、実観測|
|OR09|証跡|版、checkpoint、鮮度|
|OR10|変更影響|独立変更集合、再解決|
|OR11|API/DB|契約vector、障害復旧状態|
|OR12|GUI|操作列、選択ID、範囲、focus|
|OR13|AI不足検出|独立review済み欠落集合|
|OR14|性能|固定fixture、raw timing|
層別合格を他層に転用しない。M1でRTL条件反転をstaleとして検出してもDUT機能FAIL検出とは数えない。

## 3. Fixture構成
既存examples構造を維持。追加候補は tests/fixtures/{fixtureId}/{revision}/ に manifest.json、inputs/、oracle/、mutations/、cases/、README.md。実行結果は別runs/、巨大ログはdigest参照。manifest={fixtureId,revision,sourceRefs,artifactDigests,profileRef,assumptions,scope,stage,oracleRefs,mutationRefs,licenseRef,reviewState}。case={caseId,layer,requirementRefs,acceptanceRefs,inputRefs,expectedRefs,comparisonPolicy,negativeControls,limits}。oracle={oracleId,revision,sourceRefs,authorRole,method,independenceNotes,expectedDigest,reviewRef}。論理型候補で正式schemaではない。gold承認前はcandidate、DEMOは実証跡と区別。

## 4. IP別評価
|IP|段階|参照モデル|主要故障|
|---|---|---|---|
|sync_fifo|M0-M2|抽象queue/受理数|full/empty優先、保持、wrap、reset|
|async_fifo|M3|domain別ledger/Gray|同期段、誤domain、flag、reset|
|axi_write_arbiter|M3|owner/transaction ledger|AW stall、W owner、WLAST/B解放|
|l2_mshr|M5|line map/waiter queue|merge、満杯、refill、free|
|noc_credit|M5|VC別credit/packet ledger|credit境界、tail、stall|
|DMA|後続候補|descriptor/beat ledger|AW/W/B順序、境界、abort|
DMAは既存5 IPへの追加案で規範仕様未作成。analysis_fixtureは用途と正解の実査後分類。各IPは構成・仮定を固定、商用規格全体の準拠を主張しない。MVPに後続IPを強制しない。

## 5. 同期FIFO最初の垂直スライス
既存32bit DEPTH8 非fall-through、active-low同期reset、full同時readのみ、empty同時writeのみを維持。22の12パタン、固定vector、既存event schema候補を再利用。期待受付はpre occupancyから独立算出し、DUT受付を期待に取り込まない。
rst_n=1の12条件（empty/middle/full×wr/rd）とreset時4要求組を別集計。middle代表値4と全occupancy試験を区別。full同時要求ではwr_acc=0、rd_acc=1、post occ=7、wr_ptr保持、memory writeなし、旧先頭応答。各checkpoint独立。論理queueだけで物理memory write禁止を証明しない。既存28 edge/196期待値の参照計算報告は実RTL試験と区別し、再実行・独立承認まで新規PASSにしない。

## 6. 故障注入台帳
Mutation={id,layer,baselineDigest,mutantDigest,operator,locationRef,expectedFindingKeys,expectedNonFindings,applicability,reviewRef}。
分類: 仕様条件削除、期待削除、例外削除、条件矛盾、曖昧時点、RTL条件反転、境界±1、優先交換、保持削除、誤slice/符号、reset欠落、NBA時点誤り、SVA前件反転、checker無効化、観測欠落、trace削除/複製/誤profile、証跡旧版/DEMO、API競合、DB crash、GUI旧応答。
単一変異を基本、複合変異は別群。正常対照と同一刺激/期待で比較。正当な仕様variant、コメント移動、無関係変更を負対照にする。仕様変異では元仕様を隠した評価入力と、別保存したgoldを使用。意図した欠落以外の新規欠落は独立レビューし、未ラベル指摘を即FPにしない。
RTL mutation状態=killed/survived/equivalent_proven/invalid/unknown/not_run。baseline FAIL、compile失敗、環境違反をkilledにしない。equivalentはscope付き証明必要。仕様gap検出とRTL mutation killは別集計。

## 7. 精度評価
gold finding keyはrequirement/condition/observable/phase/profile/issue kindの型付きtuple。文章類似だけで一致判定しない。1 goldへの重複指摘は1 TP、余剰はduplicate別集計。部分一致、根拠誤り、誤scopeは別分類。TP/FP/FNは承認済みgoldと裁定済み出力のみ。precision=TP/(TP+FP)、recall=TP/(TP+FN)、F1=2TP/(2TP+FP+FN)、分母0はnull。未裁定・未探索・unknown・timeout数を併記。既知欠落recallは未知仕様の完全性を意味しない。
mutation score=K/(K+S)を有効判定済み群に限定、invalid/equivalent/unknown/not_runを別表示。全計画数と実行完了率を併記し、除外による見かけの改善を防止。必須P0 goldの見逃し/偽PASS/誤リンクはリリース阻止候補。AIの一般精度閾値は評価セット確定後に承認し、今回決めない。

## 8. AI評価分離
公開開発set、固定回帰set、未公開holdout setをfixture family単位で分離。近似変異を別setに漏らさない。holdoutのgold、変異位置、期待件数は被評価AIへ渡さない。評価入力の仕様/RTL/許可ツール、prompt、model/version、budget、attempt、出力、停止理由を保存。A/B独立探索、C裁定は人承認の補助。50件停止を完了にしない。予算超過はpartial。新規妥当指摘はgold改訂候補、旧評価を黙って上書きしない。holdout公開後は次版へ交代。

## 9. 実行と証跡
Freeze fixture→validate manifest→baseline→oracle self-test→AEL run→compare→mutation→review→report。runnerはoracle期待値をAELに注入しない。実観測と期待を別ファイル保存。run={runId,fixtureDigest,oracleDigest,toolVersions,environment,commands,seed,limits,rawArtifacts,caseResults,reviewRefs}。result={caseId,executionState,verdict,expectedRef,actualRef,diagnostics,comparisonDetails}。未実行/blocked/unsupported/timeout/errorをPASSにしない。DEMO、参照計算、実DUT、実AEL E2Eを別provenance。固定seedに加え失敗seed保存、縮小は合法性保持。Windows/Linux、CRLF、Unicode、同一入力の並列/直列比較。

## 10. 受入とCI
PR: schema/ref、固定vector、単体、契約、対象回帰。nightly候補: 全量/増分同値、mutation、複数profile、GUI、性能。release: 適用受入全件、独立レビュー、未対応一覧、証跡。外部EDAは利用可能環境のみ実行し未実行を明示。05/22/33/34/既存ATを優先し、追加候補の対応表を作成。
TEST-U01〜32（未実行）: 01 manifest digest、02 oracle独立、03 gold版、04 span、05 Unicode、06負trace、07 FIFO12条件、08 reset4条件、09 full同時、10 empty同時、11 memory観測、12 wrap、13異domain、14 AXI stall、15 MSHR merge、16 VC credit、17仕様削除、18 RTL変異、19 checker無効、20 baseline FAIL、21 compile失敗、22等価証明、23未知結果、24重複指摘、25新規妥当指摘、26分母0、27 holdout漏洩、28 DEMO除外、29 stale、30 crash復旧、31増分同値、32再現性。
## 11. 実装順・残作業
P0 DEV-003同期FIFO正本/独立gold/実RTL、P1 runner/schema/契約、P2 M1解析・trace故障、P3 M2 GUI/組合せ/レビュー、P4 M3 solver/複雑IP、P5 M4 AI holdout、P6 M5 SoC/性能。既存fixture全数監査、gold承認、実行可能vector追加、正式schema、runner実行、CI、受入ID対応、精度閾値は未完了。今回は仕様登録のみでテスト生成・実行・測定なし。次回v0.96性能評価統合。
