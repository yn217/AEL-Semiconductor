# 同期FIFOの実RTLシミュレーション

VerilatorとC++コンパイラ、makeを用意し、リポジトリのPython依存を導入する。

```sh
python tests/run_fifo_sim.py .sael-cache/fifo-sim-new
python sael.py --project .sael-cache/fifo-sim-new check
python sael.py --project .sael-cache/fifo-sim-new serve
```

出力先は未作成のディレクトリを指定する。元の評価プロジェクトをコピーし、コピー先にscoreboard、ログ、EvidenceRunを登録する。既存プロジェクトは変更しない。失敗時はコピー先の `verif/fifo_simulation_failure.log` を確認する。

`tests/rtl/fifo_verilator.cpp` は独立した論理キューで受付、応答、ポインタ、occupancyを各edgeで検査する。書き込まないセルの物理メモリ保持も検査する。12パタンの刺激・期待値が変わった場合は `fifo_case_digests.json` との不一致で実行を停止し、対応するscoreboardの見直しを要求する。

Windows/Linuxで使うVerilatorの内部信号公開形式は版により異なる。scoreboard単独の検証済み構成はLinuxのVerilator 4.028、既定のWIDTH=32、DEPTH=8。異なる版で内部信号の公開方法が変わった場合はC++アダプターの対応が必要になる。

## SVA実行

```sh
python tests/run_fifo_sim.py .sael-cache/fifo-sva-new --sva
```

Verilator 5.052で検証した。元のSVAは保持し、メモリセルの `$stable(mem[i])` をセルごとの前回サンプルレジスタとの比較に変換した互換コピーを生成する。直接の配列サンプルで発生したコンパイルエラーと、単純な別名化で発生した生成コードのサンプル共有を回避する。変換対象の形が変わった場合は停止する。互換コピーも証跡入力に登録する。

`--assert` を有効にしてscoreboardと同じ12パタンを実行する。必要な環境では `--make-arg CXX=g++` 等でmake変数を指定できる。CDC、形式検証はこの結果に含まれない。

## SVA前提条件の到達回数

```sh
python tests/run_fifo_sim.py .sael-cache/fifo-coverage-new --coverage
```

`--coverage` はSVA実行を有効にし、各assertionの前提条件に対応するcoverを互換コピーへ追加する。posedgeでの到達回数を `verif/fifo_sva_coverage.json` に保存し、未到達名を `unreached` に列挙する。生のVerilatorカウンターとそのSHA-256も保存する。これは前提条件の到達回数で、全状態の網羅率や形式的な証明を表さない。

集計JSONをcoverage成果物として登録する。Workbench右ペインの「＋ ファイル」から開ける。表示試験は `python tests/viewer_fifo_coverage.py <生成プロジェクト>`。

Verilator 5.052の実行では14種類の前提条件すべてに到達した。メモリ保持の前提条件は各セルで共通のため、セル別到達率はこの値から判定できない。

2026-12-16のWSL Ubuntu実行では12パタン、32 checkpointが成功した。メモリ書き込みをゼロに置換した別コピーではscoreboardが失敗を検出した。誤った `a_full_reject` を注入した別実行ではSVAが停止した。取り込み後のsnapshotで証跡はcurrentとなった。コマンドのハッシュはrunnerが記録し、取り込み側はコマンド実行自体を独立検証しない。

生成したプロジェクトには実スコアボードを test として登録し、各 checkpoint から共有チェック行への imported/draft リンクを作る。観測点とコードの対応を表示できる。タイミングと適用性の独立レビューが必要で、リンク作成は実行結果を意味しない。チェック行や観測点が変更され対応できない場合は生成を停止する。検査は python tests/test_fifo_scoreboard_links.py。

## 2026-12-18 再実行

コミット `5b0e06c` の FIFO を WSL Ubuntu、Verilator 5.052、Ubuntu の g++/ar で再実行した。`--coverage` により 12 パタン、32 checkpoint が成功し、14 種の前提条件に到達した。取り込み結果は `current`、`commandDigestVerified` は `false`。実行コピーとログは一時領域に置いた。

```sh
python tests/run_fifo_sim.py <未作成の出力先> --coverage \
  --make-arg CXX=g++ --make-arg AR=ar --make-arg LINK=g++
```

今回のログ SHA-256 は `ffdc002bbafaceee76fe646fca6e357a13a476caa11f92e9ee977f09d3d6ab43`、coverage JSON は `2d3a1d8d422e256638d038fb42666cb7344533036d32d7b4e4eb4cf1b48cde49`。これはローカル実行記録であり、他環境での再実行や独立レビューを保証しない。

現行 runner はコマンド配列を `ART-FIFO-COMMANDS` として登録する。手動取り込みでは `evidence import <manifest> --command-artifact ART-FIFO-COMMANDS` を指定すると、登録済みログの内容から算出したダイジェストを照合する。配列は Python の `json.dumps(commands, separators=(",", ":"))` の UTF-8 バイト列でハッシュ化する。`commandDigestVerified` は記録内容の一致を表し、コマンドの実行事実や実行者を認証しない。

変更後の Verilator 5.052 実行でも 32 checkpoint が成功し、取り込みは `current`、`commandDigestVerified=true` となった。

runner は `commandArtifactId` も保存する。再読込時に参照先とダイジェストを照合し、不一致の run は blocked とする。Verilator 5.052 の実行コピーを再読込して `current` と一致を確認した。

## 刺激到達の検査

スコアボードはケース成功行を出す前に、空・満杯・同時要求・reset・pointer wrap 等の
対象条件が実際の入力と事前状態で発生したことを検査する。条件未到達では実行を失敗させる。
共有チェッカーによるデータ検査と刺激到達の両方が必要になる。
変更に伴い draft のアンカー位置と登録ハッシュを更新した。過去の実行記録は更新しない。
実 RTL の再実行には Verilator が必要。アンカー確認には
`python -m unittest discover -s tests -p test_fifo_scoreboard_links.py` を使用する。

### Verilator 4.028 による限定再実行

Windows 10 の WSL Ubuntu で Verilator 4.028、g++、make を使用し、
更新後の実 RTL とスコアボードをコンパイルした。12ケースの `CASE_PASS` を確認した。
SVA はこの実行に含めていない。Verilator 5 の SVA・coverage 受入は別途必要。
一時コピーで Full 連続 write を3回から2回へ減らすと、
`VP-FIFO-003-02` が `scenario stimulus not reached` で終了することも確認した。
この限定実行は EvidenceRun を登録しない。

```sh
obj=$(mktemp -d)
verilator --cc --exe --public-flat-rw --Mdir "$obj" --top-module sync_fifo \
  "$PWD/examples/sync_fifo/rtl/sync_fifo.sv" "$PWD/examples/sync_fifo/verif/fifo_verilator.cpp"
make -C "$obj" -f Vsync_fifo.mk
"$obj/Vsync_fifo"
```

### Verilator 5.052 による更新後の限定再実行

WSL Ubuntu で Verilator 5.052 を一時ビルドし、現行の `prepare_sva` が生成した
互換コピーを `--assert --coverage-user` で実行した。12 ケースが成功し、
`coverage_counts` で 14 種の前提条件すべてに到達したことを確認した。
例として full reject は 6 回、empty reject は 2 回、full/empty 同時要求は各 1 回だった。
メモリ保持の値はセル別の網羅率を示さない。
この限定実行では EvidenceRun の取り込みは行っていない。
取り込みまで確認する場合は上記の runner の `--coverage` を使用する。

### EvidenceRun 取り込みまでの再実行

WSL Ubuntu、Python 3.10.16、Verilator 5.052 で現行 runner の
`--coverage --make-arg=-j4 --make-arg=CXX=g++ --make-arg=AR=ar --make-arg=LINK=g++`
を実行した。32 checkpoint が成功し、取り込みは `current`、
`commandDigestVerified=true` だった。14 種の前提条件にすべて到達した。
coverage JSON の SHA-256 は `79398f3a125dec7d71c2722bf72a409bc6fd5cdb0f1ab2557df193131faf1f81`。
生成プロジェクトは一時領域に置いた。コマンドダイジェストの一致は実行者の認証を意味しない。

## 保存済み証跡と現行原文の照合

`evidence/core/fifo-verilator-current` の `current` は取得時点の状態を指す。
現行fixtureとの照合では `ART-FIFO-SCOREBOARD` のハッシュが異なる。
保存済み結果を現行スコアボードの実行結果として扱わない。

2026-12-21 に Verilator 5.052 で更新後のスコアボードと SVA を再実行した。
32 checkpoint が成功し、14 種の SVA 前提条件に到達した。
新しい証跡は [fifo-verilator-20261221](../evidence/core/fifo-verilator-20261221/capture.json) に保存した。
取り込み時の状態は `current`、コマンドダイジェスト照合は成功。
現行fixtureとの原文ハッシュ照合も一致した。生成したSVA互換コピーを含む隔離プロジェクトでの実行であり、
独立レビューや全状態の網羅を示す証跡ではない。

```sh
python tools/capture_fifo_run.py evidence/core/fifo-verilator-current --compare-project examples/sync_fifo
python tools/capture_fifo_run.py evidence/core/fifo-verilator-20261221 --compare-project examples/sync_fifo
python tests/run_fifo_sim.py .sael-cache/fifo-coverage-rerun --coverage
```

照合は原文ハッシュのみを比較し、不一致時は終了コード1を返す。
一致してもprofile、リンク、コマンド、生成アダプターの現行性は別途確認する。
再実行にはVerilator、C++コンパイラ、makeが必要になる。

### Workbenchで保存済み実行を開く

検証済みアーカイブから新しい隔離プロジェクトを復元できる。原文のハッシュが
異なる場合や、取り込み後の実行状態が `current` にならない場合は停止する。
関連付けは未承認の草案として復元される。

```sh
python tools/restore_fifo_run.py evidence/core/fifo-verilator-20261221 examples/sync_fifo .sael-cache/fifo-review-20261221
python tests/browser_fifo_run.py .sael-cache/fifo-review-20261221
python sael.py --project .sael-cache/fifo-review-20261221 serve
```

出力先には未作成のディレクトリを指定する。復元は保存済み実行の再表示であり、
新しいシミュレーションの実行ではない。

## 決定表とデータ順序の限定実行

```sh
python tests/run_fifo_decisions.py --mutation DATA-ORDER \
  --make-arg=CXX=g++ --make-arg=AR=ar --make-arg=LINK=g++ \
  --report .sael-cache/fifo-decision-focused.json
```

[限定実行記録](../evidence/core/fifo-decision-focused.json)は Linux の Verilator 5.034 を使用した。
基準RTLで24行と12パタンが成功し、読み出し順序を変更したコピーでは
`VP-FIFO-001-01 CP-01 data order` が失敗した。SVA は無効。
実行前後で入力ハッシュを照合し、変化した場合は結果を破棄する。
記録には原本のハッシュ、各変異のコンパイル入力ハッシュ、make 引数を含む。
この記録は独立した人による仕様レビューや SVA の合格を示さない。

SVA を有効にした基準RTLのみの実行は `--sva` を指定する。
故障注入とは併用しない。Linux の Verilator 5.034 で24行と12パタンが成功した
[実行記録](../evidence/core/fifo-decision-sva-focused.json)を保存した。

SVA の接続と有効性は `--sva-control` で限定確認できる。互換コピーの
`a_full_reject` の結果を反転し、当該 assertion の失敗を要求する。
元の SVA と RTL は変更しない。Verilator 5.034 で `u_fifo_sva.a_full_reject` の
失敗を確認した。[負の対照記録](../evidence/core/fifo-sva-negative-control.json)。
この実行の成功は故障注入を検出したことを表す。

決定表ランナーから SVA 前件を計測する場合は次を実行する。

```sh
python tests/run_fifo_decisions.py --sva-coverage --log-dir .sael-cache/fifo-sva-logs \
  --report .sael-cache/fifo-sva-coverage.json
```

`--sva-coverage` は基準RTLのみで SVA を有効にし、通常実行ログと別に
`sva-antecedent-log.json` へ前件のヒット数、未到達項目、原カウンタとそのハッシュを保存する。
全前件の到達を要求する。`--sva-control` や故障注入とは併用できない。
計測結果は独立した仕様レビューの承認を表さない。

Windows などで make を使わない場合は、GCC 互換の C++ ドライバと
Verilator のインストール先を指定できる。Zig の例を示す。

```sh
python tests/run_fifo_decisions.py --verilator <verilator_bin> \
  --cxx <zig> --cxx-arg=c++ --verilator-root <verilator-root> \
  --sva-coverage --report .sael-cache/fifo-sva-coverage.json
```

`VERILATOR_ROOT` を必要とする配布物では環境変数にも同じルートを設定する。
直接ビルドは同期 FIFO の非 timing 構成を対象とする。既存の make 経路も利用できる。
[Windows 実行記録](../evidence/core/fifo-windows-direct-build.json) に実測値と制限を示す。
