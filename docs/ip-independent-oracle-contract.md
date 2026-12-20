# IP別独立Oracle・故障注入詳細 v0.34（候補）
## 1. 根拠と境界
基準commit a0215d3cdb703d1177f4567ac57c0e70686c6b46 の examples 配下5 IP仕様を照合。既存default構成のみ。RTLや内部実装を正解に使わない。33シナリオは仕様由来のレビュー候補であり独立人承認済みgoldではない。
## 2. 共通実行契約
OracleInput={fixtureId,sourceDigest,profileId,initialState,events,assumptions,oracleVersion}。eventはdomain,edge,phase,inputs,observedHandshakeを保持。期待受付は仕様から算出し、観測受付と比較してからledger更新。DUTの誤受付を期待値に取り込まない。合法性違反はenvironment_violation、回復未定義はunknown。初期状態はresetから合法prefixで構築するか、局所遷移試験と明記。局所状態を到達可能と断定しない。
OracleResult={caseId,checkpointId,requirementRefs,expected,actual,status,reason,eventRef}。statusはpass/fail/unknown/not_run、環境違反は別軸。未観測はunknown。複数checkpointの一部PASSを全体へ流用しない。reset優先、pre/sample/postを固定。異domain同時edgeは共通preを使う。正常対照と変異体を同じ入力で実行。
## 3. 同期FIFO
32×8、非fall-through。独立queueと受理数を使用。reset edgeでqueue廃棄、pointer/rd_valid/rd_data=0。通常edgeではpre queue長から両受付を独立算出、readはpre head、writeは末尾。pointerは受理数のmod DEPTHで照合。非受理writeのmemory非更新は内部観測または構造証跡を別要求。X/Zと他構成はTBD。既存24行oracleを維持。
## 4. 非同期FIFO
32×8、独立clock、2段Gray同期。外部順序ledgerは受理write/readとresetを管理。局所受付はready/request/local flagを照合。flagの正しさは別の同期pointer観測契約で検査し、DUT flagを唯一の正解にしない。送信Grayは b XOR (b>>1)、連続受理更新は1bit変化。受信sampleの飛び越しは許容。同期段数・第1段使用は構造検査。物理skew/RDC/metastabilityはsimulationで合格にしない。flag解除の厳密cycleはTBD、停止clockの解除期限を創作しない。
## 5. AXI系Write Arbiter
2 initiator、1 outstanding、INCRのみ。独立ledgerはaccepted AW payload、owner、target AW handshake済み、受理W数、B完了を保持。IDLE選択はRR、AW stall保持、target AW前W拒否、owner以外READY=0、WLAST提示だけで解放しない。B handshakeで完了、次edge以降新AW。LEN/LAST/BID違反は環境違反、回復TBD。全AXI準拠を主張しない。公平性は有限完了仮定付き。
## 6. L2 MSHR
2 bank、共有4 entry、各2 waiter。独立line mapとwaiter queue、command受理ledger、refill data、response ledger。pre状態で新規/merge/stall判定。最低番号FREEは評価案。mergeと同entry refillはmergeを含めてRESPONDへ。最後responseと新規要求同edgeではpre FREEのみ利用。同line RESPONDはstall。command/response stall保持。未知refillは環境違反。reset前応答の廃棄は環境契約と分離。公平性上限未定。
## 7. NoC
2 input×2 VC、1 output、各VC容量4。独立credit ledgerとpacket owner、pending output、flit順序を管理。pre credit>0のみ送信候補、returnは同edgeの0を救済しない。credit更新はVC別。tail/single受理のみ解放、stall中保持。Cでsend+returnの算術と到達性を分離。違反回復TBD、飽和で隠さない。ネットワーク全体deadlock freedomは対象外。評価用RTLでの実行: `tests/noc_credit_oracle.py` が `verif/noc_credit_trace_tb.sv` のポート記録だけを読み、VC別credit ledgerと入力VC別のflit列で判定する（#208）。各flitのdataは一意で、出力flitは先頭が一致する入力VC列に対応づける。C時の送信なしreturnは環境違反として記録し、DUTのviolation flagを照合したうえで、そのVCのcredit判定をresetまで止める。
## 8. 実装順と合格条件
(1) 固定局所vector、(2) resetからの合法sequence、(3) 正常対照、(4) RTL変異、(5) 仕様変異の独立レビュー。各変異は基準digest、変更箇所、意図した検出checkpointを固定。compile失敗はkilledではない。正常対照FAILは無効。仕様漏れ検出とRTL故障検出を別集計。33シナリオのpre/expectedは人可読契約であり機械実行可能な完全event列ではない。次工程でtyped vector、runner、独立gold、実RTL/SVAを作成する。
