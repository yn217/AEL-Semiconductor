# 99 総合評価用SoCプロジェクト v0.16

## 1. 範囲
P1。22/31/54/66を補完する初稿。既存MVPとschema v1の規範を維持し、拡張は契約レビュー後に導入。

## 2. データ契約
型候補: FixtureManifest, Oracle, Mutation, IntegrationScenario。stable ID、snapshot/profile、provenance、入力digest、診断を適用可能な範囲で保持。仕様意図、候補、実行証跡を分離。

## 3. 機能要求
既存同期FIFOと4複雑IPを再利用する仮想SoCを提案。Host AXI、DMA、NoC、L2 MSHR、CDC FIFOを階層接続。仕様・RTL・SVA/UVM・波形・回路図・独立oracleを段階整備。

## 4. 処理・異常系
正常対照と故障注入を分離。幅不一致、reset順序、credit漏れ、ordering違反、仕様欠落、stale証跡を個別注入。期待結果を実装抽出値から作らない。
未対応・未判定・失敗を成功扱いしない。版変更時は依存結果をstale化。原文と履歴を保持。

## 5. Workbench・連携
20の版固定APIを再利用し、対象範囲、根拠、診断、未対応を表示。正式型/APIは実装前レビュー。AI候補は承認なしに正本変更不可。

## 6. 受入
- SYS-99-01: 各故障を単独検出し正常対照の誤報を記録。未作成RTL/未実行証跡をDEMOと区別。
- SYS-99-02: 異snapshot/profileの混用を拒否。
- SYS-99-03: 失敗・中断・未対応を明示し、既存正本を保護。
- SYS-99-04: 独立oracle、再現手順、実行証跡を保存。未実行は合格にしない。

## 7. 未決事項
正式schema/API、実装、実fixture、性能・受入測定は未実施。初稿。

## 8. 詳細実装契約 v0.24（レビュー案）
### 8.1 評価SoC構成案
既存31のsync_fifo（MVP）、async_fifo/axi_write_arbiter（M3）、l2_mshr/noc_credit（M5）を個別受入後に組み合わせる。提案top=sael_eval_soc、u_host（host traffic）、u_dma（traffic source）、u_arb（2 requester AW/W/B）、u_noc（2 input/2VC）、u_l2（4 MSHR/2 bank）、u_cdc_req/u_cdc_resp（async FIFO）。arbとNoC/L2のprotocolは異なる可能性があるため明示bridge契約を設計し直結しない。信号幅、ID変換、clock/reset、credit単位、アドレス範囲は個別fixtureの採用規約から確定する。既存IPの規範変更なし。MVPには統合SoCを要求しない。
### 8.2 成果物
examples/soc_eval/（将来実装）に specs/、rtl/、verif/{sva,uvm,patterns}/、.sael/、oracles/、mutations/、evidence/、diagram/ を配置する案。FixtureManifest {fixtureId,version,stage,profileRefs,artifactDigests,oracleRefs,mutationRefs,executionStatus}。Oracle {id,targetRefs,initialState,stimuli,expectedObservations,allowedOutcomes,sourceAnchors,reviewRefs}。機能oracleとtrace span oracleを分離。抽象queue、transaction table、credit ledger、MSHR waiter tableをRTLと独立に作成。RTL未作成はnot_implemented、実行なしはnot_run、仮データはDEMO。
### 8.3 故障注入
正常baselineのhashを固定し各mutationを単独適用する。Mutation {id,baseDigest,targetArtifactRef,patchRef,expectedFindingRefs,negativeControlRef}。一度に複数故障を混ぜて検出原因を曖昧にしない。幅差、reset順序不足、credit漏れ、同ID順序違反、仕様期待欠落、stale evidenceを最低対象とする。検出箇所と正常対照の誤報を記録。静的な仕様欠落検出と実行時FAILは別。
### 8.4 操作シナリオ
要求→複数階層RTL→パタン→checker→波形、組合せセル→Gap、同名別instance、profile変更、旧版証跡、回路図overlay、複数IPの影響を評価。クロックdomainを混同しない。性能測定は96の固定データと分離してSoC規模を記録。
既存05/11/19/20の規範を維持。未確定の拡張型は正式契約レビューを経る。
### 8.6 詳細受入（未実行）
- SOCFX-D01: 全必要成果物のmanifest棚卸し。
- SOCFX-D02: 正常対照と単独mutation分離。
- SOCFX-D03: 幅不一致検出。
- SOCFX-D04: reset順序不足検出。
- SOCFX-D05: credit漏れとordering違反を別検出。
- SOCFX-D06: 仕様欠落と実行FAILを分離。
- SOCFX-D07: 未実行/DEMOを実績除外。
