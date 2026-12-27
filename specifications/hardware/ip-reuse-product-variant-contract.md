# IP再利用・派生チップ管理契約 v0.57（EXT-120候補）
## 1. 範囲
18/44/10/54とv0.55を補完。M3ローカル複数IP、M4 AI候補。MVPとschema v1は変更しない。共通IP正本、製品固有差分、統合要求、実行証跡を分離。
## 2. 識別と版固定
IPRelease {projectId,ipId,releaseId,sourceCommit,manifestDigest,publicContractDigest,dependencyRefs,artifactRefs,profileRefs,reviewRef}。releaseはimmutable、同一版名の内容変更を拒否。IPInstanceBinding {productRef,instancePath,releaseRef,profileRef,parameterBindings,overlayRefs}。同名moduleや異instanceを混同しない。依存は名前空間付きIDとdigestで固定し、branch/latestは解決候補のみ。lock manifestに推移依存、compile順、adapter版を保存。依存循環は診断し自動解決しない。異版共存はfrontendの名前解決と統合契約で確認。
## 3. 継承とOverride
ProductOverlay {id,baseReleaseRef,baseRecordRef,baseMeaningDigest,scopeRef,operations,reason,reviewRef}。operation=add/replace/deactivate、field pathと期待旧値を指定。IDの再利用による別意味への置換禁止。replace/deactivateは公開契約の許可範囲と承認を要求。deactivateは適用性の変更であり元要求削除ではない。共通要求の強制条件を製品側で無断緩和しない。複数overlayが同じ意味領域を変更する場合は競合候補、暗黙last-wins禁止。継承元・差分・有効値・根拠を別表示。
## 4. 更新と三者比較
旧base B、新base N、製品有効値 Lを型付き意味比較。L=BならNを候補、N=BならLを保持候補、L=Nなら一致候補、それ以外は競合。欠落とnullを区別。削除対変更、親子path重複、参照先変更、複数fieldの制約は追加検査。自動候補は承認ではない。旧base digest不一致は再解決要求。全overlay適用後に型/参照/制約/適用性/公開契約を再検査。
## 5. 互換性
CompatibilityScope {oldReleaseRef,newReleaseRef,consumerProfileRef,assumptionRefs,obligationRefs,scopeDigest}。port方向/幅/型、protocol、clock/reset、address map、ordering、latency、capacity、error、power、FW ABIを比較。旧consumerの合法刺激を新IPが受理可能か、旧consumerの期待する観測契約を新IPが満たすかを別検査。新規必須入力、厳しい環境前提、許容応答の拡大は破壊的変更候補。単純なport追加やSemVerだけで互換と断定しない。status=compatible_scoped/incompatible_candidate/unknown/not_run/stale。性能・物理・機能互換を別軸。
## 6. 影響解析
release→instance→製品profile→要求→義務→証跡の逆索引。変更前後の依存辺の和集合で推移閉包を探索。pin済み旧版製品は現行結果を無断staleにせず更新候補として表示。採用版変更後は影響義務をstale。未知依存は影響なしとしない。複数製品への更新は独立proposal、base snapshot CAS、部分成功を明示。外部IPは公開契約と提供元証跡を管理し内部非公開を欠落RTLと混同しない。
## 7. 検証資産
template再利用と具体化済みpattern、実行証跡を区別。対象profileで刺激、期待値、checkpoint、環境、resource identityを再具体化。v0.55 ReuseProposalを義務単位で使用。IP単体PASSをSoC統合PASSにしない。統合時に接続、CDC/RDC、address decode、backpressure、deadlock、reset、FW操作の追加義務を生成。外部証跡の版/構成/範囲が不明ならunknown。
## 8. カタログとUI
CatalogEntry {ipId,releaseRefs,publicInterfaceRefs,legalProfileRefs,licenseRef,accessPolicyRef,limitations}。検索結果は採用承認ではない。秘密RTLや証跡を他projectへ自動複製しない。製品×IP版Matrix、継承元と差分、三者比較、影響製品一覧、互換性診断、証跡由来を表示。旧profileタブを固定。ローカルcacheはrelease/profile/digestで分離。正式schema/API/DDL未確定。
## 9. 合成例
共通FIFO release AのDEPTH=8を製品Xが8、製品Yが16へ変更する仮例。新release Bでdefault=12ならXは12候補、Yは競合候補。DEPTH=16/12は既存FIFO保証範囲の拡張を意味しない。別製品がAにpinされたままなら現行証跡を変更しない。新releaseのreset/受付規則変更は統合義務も再評価。
## 10. 受入
合成scalar三者比較と依存閉包のみ簡易確認。実Git複数repo解決、意味比較、互換性証明、証跡転用、独立gold未実施。

### 版付きインターフェース比較の記録
`python ip_compat.py --old-project OLD --new-project NEW --module MODULE --old-release A --new-release B --record compatibility.json`
で比較結果を新規ファイルに記録する。既存ファイルは上書きしない。明示したドメイン定義は
`--old-domains` と `--new-domains` で指定できる。未指定の軸は unknown として扱う。
記録は入力記述の digest、比較結果の digest、未審査状態を保持する。プロトコルやタイミング等の
互換性証明と自動置換は行わない。
