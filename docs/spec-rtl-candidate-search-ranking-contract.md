# STR-04 仕様・RTL関連候補探索とランキング（候補）
[STR-01](spec-rtl-semantic-trace-contract.md)、[STR-02](spec-semantic-ir-contract.md)、[STR-03](rtl-semantic-dependency-index-contract.md)を補足。検索順位は関連性の仮説であり実装正当性・承認・確率ではない。
## 1 入出力
Query={snapshotId,profileId,atomId,role,termRefs,guard,effects,timing,scopeHints,budget}。Candidate={candidateId,atomId,fragmentRefs,dependencyPaths,role,profileId,featureValues,score,contradictions,unknowns,origin,indexDigest}。正本spanのない候補は未解決として別表示。snapshot/profile不一致は現行候補から除外。未解析領域を検索済みにしない。
## 2 多経路検索
A 明示REQタグ、B 承認済み用語辞書とalias、C identifier分割・日本語英語対訳・全文索引、D AST role/型/演算子、E read/write/control依存slice、F 階層port/instance/parameter、G AI意味検索（任意）。各経路の候補をunionし、同一profile・fragment集合・roleで重複排除し根拠を併合。名前一致なしでもD/E/Fで探索可能。AIが返すpath/行は索引で検証し架空span拒否。AIなしでもA–Fを利用可能。
## 3 用語対応
TermBinding={termId,symbolRefs,scope,profile,relation,approvalRef}。例「受付」→rd_accept、「読み出し要求」→rd_en、「空」→empty。要求と受理、fullとalmost_full、active lowとactive highを混同しない。辞書候補は未承認、同名別scopeは別候補。略語展開・snake/camel分割は検索用のみ、正本identifier変更禁止。
## 4 順位
候補初期重み（未校正）: role適合25、意味式/動作適合25、依存経路20、用語対応15、階層/構成10、時点5。各featureは0/0.5/1またはunknown。score=sum(w*f)でunknownは0寄与、別にknownWeightを表示し欠測を再正規化しない。明示矛盾は別フラグとし通常候補と要確認候補を分離、隠さない。タグやAI confidenceのみで高順位にしない。安定順はscore降順→knownWeight降順→canonical fragment key昇順。異なるrole間のscoreを充足率として集約しない。重み・辞書・索引・アルゴリズム版を保存。
## 5 意味照合
guard/effect/timingを個別比較。論理式は型・幅・符号・4値・適用条件を保持。交換可能な演算の正規化は意味保存が確認できる場合のみ。構文類似は等価証明でない。例「空でない時Read受付」対 rd_en && !empty はrd_enの追加条件を原文の適用範囲と照合。full優先、reset優先、追加maskは反証候補。未知条件はunknown、RTLから仕様を補完しない。
## 6 複数箇所の候補
guard定義、guard利用、データ代入、状態更新、clock/resetをrole別に束ねる。必須role集合と不足を表示。異なるmoduleでもport接続とprofileを根拠にbundle化。無関係な高score断片の直積禁止。AND必須/OR代替はSTR-01に従う。候補束は個別scoreと欠落を保持し平均で不足を隠さない。
## 7 探索予算
初期候補: 各経路200件、union最大1000件、詳細表示20件、bundle最大50件、依存探索はSTR-03上限。安定順と打切り理由、経路別件数、未探索frontierを返す。上限到達は未実装の証明でない。追加探索・scope拡大は明示操作。非同期cancelとselection token、snapshot照合。既存承認済みリンクは検索順位で置換しない。
## 8 AI連携
サブスクリプションAIへの手動export/importまたは対応adapterを任意利用。対象原文、候補span、profile、質問、入力digest、回答、出所、日時を保持。AIに正本変更・自動承認を許さない。外部送信は明示確認、機密情報の範囲制御。AI停止時も決定的検索を維持。
## 9 GUI
仕様確認→関連付けgroup→候補探索。原文/RTLを主表示、右下dockに直接候補/依存経路/矛盾/未探索をタブ分類。候補行にrole、path、行、根拠、score内訳、未確定事項。選択時のみ関連線最大3本。複数候補は明示選択案（既存契約との差は正式採否事項）。逆引き・pin・履歴・上下比較維持。承認は別操作。
## 10 評価
独立goldは要求atomごとに必須span集合、代替集合、負例、profile、曖昧理由を固定。Recall@K、Precision@K、MRR、必須role完全取得率、誤scope率、打切り率、p95検索時間を別計測。未確定goldは分母から除外し件数報告。学習/重み調整と評価fixtureを分離。FIFO/AXI/CDC/Cache/NoCで評価、数値合格閾値はSTR-07で決定。
## 11 受入候補
STR4-01 タグ、02 alias、03 日英用語、04 名前不一致、05 同名別scope、06 role不一致、07 4値/符号、08 追加条件、09 reset優先、10 複数span、11 階層bundle、12 profile除外、13 重複併合、14 unknown重み、15 安定tie、16 打切り、17 cancel、18 AI架空span拒否、19 AIなし検索、20 旧承認維持、21 逆引き、22 GUI根拠、23 gold評価、24 未探索と未実装区別。固定fixture・正式schema/API/DDL・実装・試験未済。

## L1構文候補の実装範囲

RTL原文検索ダイアログからモジュール、信号、書込み・読出し・制御を指定できる。既存のSV構文索引を選択モジュール単位で再利用し、候補の原文範囲へ移動する。索引はsnapshot内の容量制限付きキャッシュに保持する。結果は表示上限20件と総件数、解析レベル、診断を返す。

同名信号の解決は構文上のモジュール範囲に限定する。型・階層・時間・意味等価の判定、承認済み仕様語彙対応、候補束、正式承認は未実装。検索結果は承認やPASSに変換しない。

対象試験は `python -B -m unittest discover -s tests -p test_rtl_candidate_search.py`。同期FIFOの実RTLと小規模な複数モジュールで構文候補を照合する。

「要求からRTL候補」では選択中要求の受入条件に登録された観測信号を用い、指定モジュールの書込み・読出し・制御候補を検索する。条件、期待、時点と候補を併記する。信号名は検索語としてのみ利用し、仕様の意味分解や関連承認を行わない。識別子として検索できない観測項目は未検索として返す。

受入条件の構文木にある識別子と、解析できた期待等値の対象も検索語に含める。各候補群の `signalRoles` に条件・観測点・期待値の対象を区別し、対応する受入IDを保持する。解釈できない自然言語から識別子を推測しない。信号数は合計32件までとする。

「条件を読むRTLを探す」では、選択した受入条件の識別子を読み取る代入と、制御に使う代入を別々に検索する。異なる識別子の一致数が多い順、同数なら原文順で最大20件を表示する。候補の出力名が期待値の対象と異なっていても探索できる。演算子、否定、型、時点、階層接続の一致はこの順位では判定しない。未解析条件から候補を生成しない。

HTTP対象試験は `python -B -m unittest discover -s tests -p test_browse_http.py -k test_requirement_rtl_candidates`。

## 構文依存の探索

RTL候補検索で上流・下流依存を選ぶと、同一モジュール内の読出し・制御信号から代入先への辺を最大8段、2000信号、5000辺まで探索する。循環は再訪として表示し、上限に達した境界を返す。各辺から代入原文へ移動できる。

構文上の識別子による探索であり、階層接続、同名局所変数、bit範囲、クロック境界、実行時到達性は確定しない。パーサーの依存ヒント上限や祖先探索上限に達した場合は部分解析として診断する。

要求からの候補一覧では、解決済み仕様アンカーへの移動、受入条件IDの表示、観測信号からの上流・下流探索を提供する。探索結果から逆方向や未探索境界へ移動できる。

## 順位の根拠

`rtl_candidate_ranking.py` は第4節の重みを使用し、未知項目を再正規化しない。矛盾ありの候補は後順位に置き、同点は既知重みと正規キーで整列する。候補の詳細から各項目の値と根拠を確認できる。

現行検索が供給するのは識別子一致、構文モジュール範囲、読出し・制御ヒントの部分値のみ。意味、時点、仕様上の役割、実際の階層接続は未確認として扱う。スコアは確率や承認状態ではない。

## 二値条件の照合

要求の条件式と単一観測等値を、同名信号を独立した1ビット二値入力と仮定して連続代入と照合する。最大8変数の全組合せを調べ、条件成立時の不一致には入力例を返す。条件が成立不能、複数期待、未対応演算、手続き代入、上限超過は未判定とする。要求検索1回につき照合は最大64件。

これは仮定下の構文式照合であり、実際の信号制約、幅・符号、X/Zの仕様適合、階層、クロック、reset時系列は検証しない。承認やシミュレーションPASSには変換しない。

二値照合が一致した候補には、補助検査として1ビットの0/1/X/Zを最大6変数、要求検索あたり16件まで探索する。条件が明確に真の組合せで不一致があれば反例を表示し、条件自体が不明の組合せ数も示す。同期FIFOのMVP保証範囲は既知の0/1であり、X/Zの仕様確定や幅・階層・時系列の検証は別途必要。
