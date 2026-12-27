# STR-06 仕様・RTL変更追跡と影響解析（候補）
[STR-01](spec-rtl-semantic-trace-contract.md)、[STR-02](../data-model/spec-semantic-ir-contract.md)、[STR-03](../hardware/rtl-semantic-dependency-index-contract.md)、[STR-04](spec-rtl-candidate-search-ranking-contract.md)、[STR-05](../ai-harness/spec-rtl-link-review-ai-exchange-contract.md)、[10](10-link-resolution-and-impact.md)を補足。既存承認契約を変更しない。
## 1 比較単位
ChangeSet={id,beforeSnapshot,afterSnapshot,beforeProfile,afterProfile,parserVersion,irVersion,changes[],completeness}。Change={id,kind,beforeRefs,afterRefs,sourceDiff,semanticDiff,dependencyDiff,certainty}。原文、構文、意味射影、依存閉包、構成digestを別比較。解析不能や版不一致はunknown。Git rename/diffは補助であり同一性証明ではない。
## 2 変更分類
位置のみ、通常コメント、識別子rename、式/定数、幅/符号、guard、優先順位、clock/reset、状態更新、port接続、parameter/generate、macro/include、追加/削除、分割/統合、解析不能。仕様側は文移動、用語、条件、効果、時点、例外、適用範囲、表/脚注/参照変更。directive、属性、表構造、数式を空白・コメント扱いしない。
## 3 アンカー再解決
旧承認anchor→明示ID→同一scope/kind/fingerprint→symbol対応→依存近傍→分割統合候補。全必須spanの一意対応、原文意味、profile、依存閉包、relation/role不変を確認した位置のみ変更に限り既存承認維持。同一fingerprint複製はambiguous。renameやmodule移動は候補であり自動承認禁止。削除missing、部分欠損partial、解析不能unknown。旧spanを現行として描画しない。
## 4 分割統合
Mapping={oldRefs,newRefs,cardinality,roleCoverage,dependencyEvidence,reviewState}。1:1/1:N/N:1/N:Mを区別。always分割はguard/effect/timingの全必須role、module分割はport経路とinstance/profileを確認。候補束を生成し旧trace履歴を保持。新traceは明示承認、旧IDの無断再利用禁止。形式等価証跡があっても適用scopeと仕様関連性の確認を省略しない。
## 5 影響探索
変更atom/fragment/symbol/profileをseedに直接trace逆引き→STR-03依存辺→関連atom/obligation→検証pattern/checkpoint/evidence。DATA/CONTROL/STATE/CLOCK_RESET/PORT/PARAMETER/CALL/MEMORYを区別。旧新両graphのunionで削除辺の影響も拾う。profileとbit範囲を保持。visitedと予算はSTR-03に従い打切りfrontierを保存。直接/間接/構成/不明を区別。影響なしは探索範囲が完全で根拠がある場合のみ。
## 6 判定と保存
Impact={id,changeId,affectedRef,paths,reason,certainty,requiredAction,beforeDigest,afterDigest}。action=relocate/review/relink/reparse/retest/investigate。関連解決状態、承認鮮度、機能評価、証跡鮮度を独立管理。意味変更で旧承認stale、過去証跡を削除しない。再レビュー後も実行検証は別。snapshot/indexをimmutable publish、CASで現行revision照合、競合時再計算。未解析部分は保守的に要確認。
## 7 例
FIFO rd_accept=rd_en&&!empty に !flush 追加: guard変更→Read受付仕様、rd_data/rd_ptr制御依存、関連checkpointを再確認。コメント追加のみで一意・依存同一なら位置更新。DEPTH変更はpointer幅/full判定/構成依存試験を再確認。仕様のFull時同時Read例外追加はguard/priorityの関連RTLを再探索。CDC synchronizer段数変更は受信側timing候補を再確認し安全性を断定しない。
## 8 GUI
変更レビュータブ→版選択→変更一覧→影響範囲→再関連付け/再レビュー。旧新原文/RTL差分と関連仕様を切替、右/下dockに直接影響/間接影響/構成/未解析。変更箇所と仕様spanを精密強調、直接関連線最大3本。旧版明示、削除は旧paneのみ、候補選択で現行へ移動。承認維持理由と再レビュー理由を表示。AIは補助判断、旧回答stale。pin/履歴/selection token維持。
## 9 受入候補
STR6-01 コメント移動、02 directive変更、03 複製曖昧、04 rename、05 式変更、06 guard追加、07 幅符号、08 reset、09 clock、10 always分割、11 module分割、12 統合、13 削除、14 部分span、15 parameter、16 macro/include、17 仕様表、18 脚注参照、19 旧辺影響、20 循環打切り、21 解析不能、22 旧証跡保持、23 CAS競合、24 GUI旧新差分。固定fixture・正式schema/API/DDL・製品実装・試験未済。
