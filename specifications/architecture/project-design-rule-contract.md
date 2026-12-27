# v0.90 プロジェクト固有設計ルール（EXT-109候補）

## 1. 目的・対象
設計チーム固有のルールを、RTL・検証パタン・実行証跡と別の版管理対象として登録する。同じ FIFO でも「このプロジェクトでは Full 時の置換 write を認めない」といったローカル方針は、採用版・構成・対象インスタンス・根拠を明示する。一般規格や製品仕様へ自動昇格しない。

M3 は手動管理のルールパック、決定論的評価、既存比較画面への表示までの候補。M4 の AI は候補・質問・説明に限定。M0–M2、正式 schema/API/DDL、ブラウザ比較画面の既定レイアウトは変更しない。式と phase は [EXT-108](../hardware/semiconductor-rule-dsl-contract.md)、設計意図は [v0.42](../hardware/design-intent-rule-contract.md)、接続の評価は [EXT-106](../hardware/ip-cross-consistency-contract.md)、任意外部実行は [EXT-150](../integration/plugin-sdk-contract.md) を再利用する。

## 2. 論理型
| 型 | 最低限の項目 |
|---|---|
| RulePackRevision | pack ID/revision/digest、所有チーム、対象プロジェクト、状態、固定した親 pack 参照、由来、適用開始条件 |
| ProjectRuleRevision | rule ID/revision、根拠種別と anchor、対象選択子、評価種別、固定 evaluator/program ref、severity、blocking、locked、独立 review ref |
| Override | 親の rule ID/revision/digest、置換 rule ref、縮小 scope、根拠、承認 ref |
| RulePlan | snapshot/profile/elaboration、採用 pack/digest、全対象の inventory、除外と未解決、依存閉包、evaluator 版 |
| RuleTarget | stable instance path、module ref、profile、必要に応じ端点/slice/domain/event・phase |
| ProjectRuleResult | plan/run/attempt、rule revision、target、evaluation、証跡、根拠 span、reason、waiver ref（あれば） |

識別子が同名でも instance と profile が違えば別 target。path の文字列検索を信号結線の証明に使わない。根拠種別は、製品仕様、採用規格の固定条項、ローカル設計方針、設計判断を区別する。RTL から逆引きした方針は候補であり、承認がない限り必須ルールにしない。

## 3. 採用・継承・適用対象
1. pack は draft → in_review → approved → retired。採用は承認済み digest を profile ごとに固定し、旧版を履歴に残す。承認後の本文編集は新 revision とし、旧承認を引き継がない。規範を担う pack を解決できない場合、必須 scope の計画を blocked にする。
2. 継承は固定依存の DAG。循環、異版を要求する diamond、同一ルールに対する未解決の競合は計画エラー。同一 digest を経路違いで参照した場合は一度だけ評価。ファイル順や最終書込み順で勝者を決めない。
3. 置換は元 rule の正確な revision/digest と変更理由を指定する。既定は継承維持。locked の置換は拒否する。置換が正当に承認され、適用範囲の包含が明示的に成立する場合だけ、その範囲を子 revision に差し替える。範囲未確定、異なる親版、重複して優劣不明の置換は採用しない。UNLOCK や適用除外の代用として override を使わない。
4. selector は明示 profile、instance、module/role、必要な interface 種別を固定した elaboration に解決する。空一致は `no_targets`、情報不足は `unknown_scope`。適用無しという結論は根拠が揃い、必須 scope ではレビューされた場合のみ記録する。選択子を黙って広げない。
5. 製品仕様に反するローカルルールは両方の anchor を提示して `policy_conflict` とする。RTL 書換え・適用免除・仕様の優先順位付けは自動で行わない。

## 4. 評価・証跡・判定
- 構造ルールは instance/port/net に対する型付き graph を評価する。階層境界を辿れない・blackbox から信号出所を確定できない場合は unknown。時系列ルールは EXT-108 の評価順と sample phase を使用する。例：post-update の Full を用いて同一 edge の write 可否を判定しない。
- 期待と観測を分ける。たとえば drain ルールは、完了数だけでなく一意な ID と有効な観測境界が必要。全処理が完了したはずの境界が宣言されていない場合は outstanding で止める。終端 ID が観測できなければ、count が 0 でも drained を主張しない。ID 再利用時は規約上の識別 scope と世代を明示。別イベントへ推測で割り当てない。
- assessment は `pass/fail/unknown/not_applicable`（EXT-108 での scoped な意味）を保持する。実行状態（未実行・打切りなど）、証跡鮮度、blocking、waiver は独立軸。承認済み waiver は gate 上の扱いを変えるだけで、元の fail を上書きしない。免除期限は UTC 瞬間で固定し、評価時刻が期限以上の場合、または対象版・scope の不一致時は免除しない。
- 同じ snapshot と profile でも pack、rule、selector、evaluator、scope、観測 digest の変更で関連証跡を旧版扱いとする。表示フィルタで完了分母は変えない。必須 rule の unknown や未実行を除外して「適合」と表示しない。既知 fail と未評価は併記する。監査全体の進行・適合判定は [EXT-155候補](../analysis-engine/continuous-consistency-audit-contract.md) へ委ねる。

## 5. 具体例と Workbench
- **FIFO 受付:** Profile A は Full の同時要求で write を拒否し read のみ受理、Profile B の仕様は置換 write を明示許可すると仮定する。Profile A 限定の方針を B へ持ち込まない。B に意図せず適用した場合は、RTL の違反と決める前にルールと製品仕様の競合を示す。
- **NoC/AXI の完了:** issue A → issue B → complete A → complete B が対照。最終イベントが再度 complete A でも件数は 2/2 だが、二重完了と B の未完了を検出する。完全な drain 境界でのみ B の leak を確定する。
- **CDC 構造:** チーム規則が対象に指定した単一ビットの同期化だけを評価する。多ビットバス、Gray、ハンドシェイクを一律に同じ段数へ置換せず、それぞれの設計規約へリンクする。

既存の左右比較・関連線を利用し、左に規範の原文、右に RTL・検証パタン・証跡を切替表示。選択した違反から instance と信号端点へジャンプできる場合だけ線を引く。下部または右の詳細に反例、phase、版、waiver を表示。AI の説明・質問は決定論的結果と別欄に置く。未解決アンカーに架空の線を描かない。候補 API：`rules.previewPlan`、`rules.queryTargets`、`rules.queryResults`、`rules.getEvidence`。外部送信・任意コード実行・正本編集の権限は追加しない。

## 6. 受入と次工程
[固定ケース AT-109-01〜12](../../tests/contracts/project-rule-acceptance-vectors.json) を候補として登録する。正常、異常、曖昧、旧証跡を区別する。固定ケースは製品 Core・ブラウザ・SV/EDA の試験結果ではない。実装前に独立レビューで根拠、正解、曖昧な適用を照合する。実装時は同一入力の全量・増分結果、旧 attempt の拒否、固定版の読戻し、無許可外部処理なしも確認する。

次工程は EXT-155 の既存監査契約をロードマップと照合し、各項目の完了条件・根拠と重複を整理すること。新しい監査エンジンを重複定義しない。
