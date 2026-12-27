# 18 大規模SoC・複数IP・チーム運用仕様 v0.3

## 1. プロジェクト境界
MVPは1 Git worktree・1 project・選択中1 profile。M3以降に複数IP、構成切替、依存IPを導入。共有サーバー・権限管理・同時編集は後続で別途実装し、ローカルのレビュー記録を認証済み監査ログと称さない。

Project = {projectId, root, schemaVersion, ips, profiles, dependencies, authority, policies}
IP = {ipId, root, owner, specRoots, rtlRoots, verifRoots, topDefinitions, publicInterfaces}
IP横断の参照は projectId/ipId/entityId の組で解決。既存02のプロジェクト内一意IDを維持し、外部projectのIDは名前空間付き。相対パスを他IPへ越境させず、宣言された依存経由で解決。IPの名称変更はipId不変。

## 2. 構成・バリアント
profileはコンパイル情報・top・parameter・feature・依存IP版を含む。仕様適用性とコンパイル構成は別に保持し、一致を検査。製品A/B、debug有無、異なるbank数やbus幅などは同じ定義から別instanceを作り得る。
profile変更で現行リンク・証跡を再解決。異profileのPASSを流用しない。共通証跡を使用する場合は構成非依存性と承認範囲を記録。
Workbenchのproject/IP/profile切替は上部コンテキストバー。比較中タブの旧profileを明示し、無断切替しない。全profile集計は別画面で分母と内訳を提示。

## 3. 上位仕様とIP仕様のトレース
SoC要求→IP要求→RTL/検証パタンという段階を明示。上位要求から下位要求へのrefines、allocated_to、interface contractを使用。上位要求が複数IPをまたぐ場合は対象IPと統合検証の義務を保持。個々のIPのPASSだけで統合要求をPASSにしない。
外部IPは blackbox として提供元、版、公開契約、既知制約、証跡を管理。内部RTL非公開であることをmissing実装と区別し、適用ポリシーに従って承認済みNAまたは外部証跡を必要とする。

## 4. 共同作業とGit
.saelの正本は小粒度のID別ファイルを基本にする。大きな単一YAMLの同時編集を避ける。決定論的整形・並び順、UTF-8、schema version、migration command。索引、UI個人設定、巨大ログ、秘密情報はGitへ含めない。
リンク提案と承認を区別。PRレビューで要求、リンク、証跡、変更影響を確認。merge後に再index/check。異なるPRが同じIDを編集した場合は競合として検出し、後勝ちで上書きしない。承認の基準digestが異なればstale。承認者IDは運用上の識別子であり、ローカルの記録だけでは本人性を証明しない。
共有運用ではGitの権限・PR保護・CODEOWNERS等の外部管理を利用できるようにするが、具体的な組織規則はproject設定に従う。

## 5. CI
PR差分に対して sael index、sael check --strict、sael impact を実行。必須の解析、型/参照、リンク、適用性、版整合性をチェック。既存不具合を許容する場合は期限付きbaseline/waiver、理由と承認者を持つ。新規違反や期限切れは失敗。診断はIDと原文spanを持ち機械可読JSON/人向けレポートで出力。外部EDA実行は既存のCIから証跡manifestとして連携する。CIにLLMを必須にしない。
大規模SoCでは変更IPと依存先を増分索引する。解析不能領域がある場合は適切な範囲をunknownとし、全体の成功を装わない。

## 6. 大規模表示
IP/章/階層のツリーは遅延展開。関連リンク一覧、全文検索、マトリクスはページングと仮想化。選択したIPや要求から関連する外部IPを開く際は元のタブを保持。巨大な全SoC関係グラフを既定表示にしない。
規模別fixture: small=100要求/500リンク、medium=10k/50k/100万RTL行（03の目標）、large=100k/500k/1000万RTL行（後続の負荷試験、性能値は実測後決定）。indexの初回/増分、検索、左右遷移、メモリ、ディスクを別計測。外部IPキャッシュは版と構成で分離。

## 7. 受入
OPS-AT-01: 異なるIPに同名moduleが存在しても誤ジャンプしない。
OPS-AT-02: 同一IPの異profileで幅・適用要求・証跡を混同しない。
OPS-AT-03: SoC統合要求と個別IP要求の検証結果を独立管理。
OPS-AT-04: 競合する2つの変更提案を検出、無断上書きなし。
OPS-AT-05: 依存IP版変更で対象リンクと証跡を要再評価。
OPS-AT-06: CIが決定論的に新規違反/期限切れwaiverを報告。
OPS-AT-07: 大規模fixtureでUI操作性能と索引性能を分けて記録。
