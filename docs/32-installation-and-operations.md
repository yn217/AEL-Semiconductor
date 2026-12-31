# 32 ブラウザ版の導入・運用・障害復旧仕様 v0.7

27を補足するMVP配布・運用契約。対象はWindows 10/11とLinux。依存版と配布方式は技術検証後に固定する。以下のコマンドは実装目標。

## 1. 導入方式
開発者: リポジトリclone、lockfileに従う依存解決、CoreとWebのbuild/test。ユーザー: ビルド済みWeb資材を同梱したローカルCLI配布を第一候補。Python runtime/Slang等の依存をどこまで同梱できるか、ライセンス、配布サイズ、Windows対応をDEV-001で評価する。
初回起動はネットワークを必要としない状態を目標にする（インストール時の依存取得とは区別）。配布物に外部CDNを含まない。依存lock、SBOM候補、版表示、アンインストール手順、オフライン導入手順を準備。
```powershell
sael --project "D:\chip\my_soc" init --dry-run
sael --project "D:\chip\my_soc" index
sael --project "D:\chip\my_soc" serve
```
既存projectを初期化する場合は差分プレビュー。RTLや既存仕様書にタグを強制追加しない。

起動前の依存診断は `sael --format json doctor` で実行できる。プロジェクト指定は不要。各依存の版とインポート結果を表示し、利用できない依存があれば終了コード1を返す。版の適合は依存lockと照合する。

ポートが使用中の場合は `serve --port 9000` などで別のポートを指定する。`serve --port 0` は空きポートを自動割当し、実際のURLを端末に表示する。停止は起動端末の Ctrl+C を使用する。ブラウザを閉じてもサーバーは停止しない。

### オフライン配布物の作成

対象OS・CPU・Python版と同じ環境で以下を実行する。依存取得時のみネットワークを使用する。

```powershell
python -m pip download --only-binary=:all: --dest wheelhouse -r requirements.txt
python src/sael/core/release_bundle.py build wheelhouse sael-offline
python src/sael/core/release_bundle.py verify sael-offline
& ./sael-offline/install.ps1
& ./.venv-sael/Scripts/python.exe -B ./sael-offline/sael.py --project ./sael-offline/examples/sync_fifo check
```

Linuxでは同じ手順で配布物を作成し、`sh sael-offline/install.sh` を実行する。CLIは `.venv-sael/bin/python -B sael-offline/sael.py` で起動する。インストーラーは配布物の隣に仮想環境を作る。既存環境がある場合は上書きしない。

配布ビルドはGitの追跡対象ファイルを使用する。未追跡のレビュー記録やローカル設定は同梱しない。追跡対象の内容は作業ツリーから読み込むため、配布前に変更内容を確認する。展開済み配布物からの再ビルドでは、検証済みmanifestの一覧を使用する。

ビルド時にwheelの依存解決と実行環境との互換性をオフラインで検査する。配布物にはハッシュ付きlock、ファイル一覧、依存メタデータのSBOMを含む。SHA-256一覧は改変検出用で、配布元の認証には別途信頼できる経路または署名が必要。依存ライセンスの最終確認は配布前に行う。実行時は `-B` で配布物内へのbytecode書き込みを防ぐ。

Windows 10 / Python 3.10.9 と WSL Ubuntu / Python 3.10.22 で、配布物の作成、依存のオフライン導入、WorkbenchのHTTP応答とsnapshot取得を確認した。導入後の起動確認は `python tests/bundle_smoke.py <配布物> <仮想環境のpython>` を開発リポジトリから実行する。

新規配布物と配布物からの再ビルドをそれぞれ隔離導入する場合は、対象環境用の wheelhouse を用意し、`python tests/bundle_install_smoke.py wheelhouse <新規出力ディレクトリ>` を実行する。両方の manifest、依存関係、既存 fixture の HTTP 起動を検査する。出力先の `evidence.json` に依存のハッシュと元ファイルとの差分を記録する。出力先は既存ディレクトリを指定できない。

アンインストール時は停止後、配布物と対応する仮想環境を削除する。プロジェクトの正本とユーザー索引キャッシュは別管理とする。

## 2. 起動と停止
1. CLIが設定/許可root/profile/依存を検査。
2. 既存索引が一致すれば再利用、未作成なら初回索引（進捗表示）。
3. loopback APIとビルド済みWeb資材の配信を開始しブラウザを起動。
4. 停止は起動端末のCtrl+Cまたは明示したローカル停止操作。未保存のレビューdraftは必要に応じて通知。ブラウザタブを閉じただけで他タブのサーバーを停止しない。
起動中に別プロセスが同じportを使用する場合、既存プロセスをkillしない。別portを案内。複数projectを別サーバーで開く際はセッション、キャッシュ、保存先を分離。

## 3. データ保存
正本: project内の.saelと既存仕様/RTL/verif。生成索引: .sael-cache。個人表示設定: OSユーザー設定領域または明示したproject別設定領域。ログには原文全文やトークンを既定記録しない。
キャッシュ削除は正本を消さない。索引再構築に必要な入力と版を確認。アプリ更新前にschemaVersionとmigration dry-runを確認。正本の変更はバックアップ/差分確認後。未知schemaの強制変換を禁止。
大容量ログ/波形の取り込みは原本参照とhashを基本。コピーする場合は保存先と容量を明示。

索引は既定でOSユーザー領域のプロジェクト別キャッシュに保存する。オフセット索引が破損した場合は、対象プロジェクトのWorkbenchとCLIを停止してから次を実行する。

```powershell
python sael.py --project <project> cache-recover
python sael.py --project <project> cache-recover --apply
python sael.py --project <project> index --full
```

最初のコマンドは整合性を検査する。破損時の `--apply` は対象DBを別名で隔離する。正常なDB、正本、他のキャッシュは変更しない。journal/WALが残る場合は隔離を停止する。

## 4. 障害時の表示と復旧
|障害|画面/CLI|復旧|
|---|---|---|
|設定不正|対象ファイル、キー、診断|設定修正後再起動|
|パーサ未導入|原文閲覧可、解析不可|対応依存導入、再索引|
|コンパイルエラー|解析範囲とエラー表示|RTL/構成修正|
|索引破損|旧版があれば旧版明示|正本から再構築|
|権限不足|対象path、操作不可|許可範囲見直し|
|ディスク不足|新snapshot公開停止|空き容量確保|
|通信切断|保存不可、旧キャッシュ明示|再接続|
|外部更新競合|409、差分再確認|再読込/再レビュー|
ブラウザに白画面のみを出さない。起動ログに問題の切り分け情報を残す。診断エクスポートはproject名/パス/原文の含有を確認し、外部送信は自動で行わない。

RTL の比較ペインでは「比較の補助」から「RTL 折り畳み」を有効にすると、索引で確認した module 境界に展開ボタンを表示します。折り畳んだ範囲へ関連箇所から移動すると自動展開します。設計単位が読込窓を越える場合は「単位の次へ」で次の行へ移動できます。境界を解析できないファイルには折り畳みを表示しません。
module 行の「内部を解析」で、その設計単位の always、if、case を個別に折り畳めます。構文解析には既存の単位サイズ・ノード数の上限が適用されます。未対応の構文や上限超過時は内部の折り畳みを表示しません。

「パタン併記」を開いた横並び表示では、RTL とパタンの間の境界をドラッグして幅を調整できます。境界にフォーカスして左右キー、Home、End でも調整できます。幅はプロジェクトとプロファイルごとにブラウザへ保存します。幅が不足すると上下配置に切り替わります。

## 5. 受入
OPS-WEB-01: 新規環境で説明通りにインストール、起動、同期FIFOをブラウザ表示。
OPS-WEB-02: インターネット切断後も既存索引で閲覧、検索、左右ジャンプ。
OPS-WEB-03: port競合、空き容量不足、パーサ欠落で正本不変。
OPS-WEB-04: キャッシュ削除後に再索引し同一入力の判定一致。
OPS-WEB-05: version変更、未知schema、migration dry-runを確認。
OPS-WEB-06: アプリ停止と再起動で設定/保存済みリンク維持、未保存操作を誤承認しない。

### 隔離配布の起動確認

配布物の外に新しい作業ディレクトリを指定し、インストール済み環境の Python で実行します。同期 FIFO を複製し、新規起動と再起動、原文不変、manifest を確認します。

```powershell
python tools/verify_offline_bundle.py BUNDLE VENV_PYTHON NEW_WORKSPACE
```

Windows での実行結果は [C25 証跡](../evidence/distribution/c25-windows.json) を参照してください。
