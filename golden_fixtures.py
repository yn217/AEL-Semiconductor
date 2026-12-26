"""Original synthetic specification candidates. All gold labels require independent review."""

# Each pair is authored as source text and candidate obligations. The renderer never derives
# obligations from prose. No external standard is assumed.
CASES = {
    "FIFO": [
        ("NORMAL", "Reset解除中、Full=0かつWR_REQ=1ならWriteを受理する。", ["この条件でWriteを受理する"]),
        ("EXCEPTION", "Reset中はWriteを受理しない。受理された最終EntryのWriteでWrite Pointerを0へ戻す。",
         ["Reset中はWriteを拒否する", "最終EntryへのWrite受理時にWrite Pointerを0へ戻す"]),
        ("GAP", "Full=0かつWR_REQ=1ならWriteを受理する。Full=1かつRead受理時のWriteは未定義。",
         ["Full=0かつWR_REQ=1でWriteを受理する"]),
        ("CONFLICT", "Full=1ではWriteを拒否する。同時にReadを受理したFull=1ではWriteを受理する。",
         ["Full=1でWriteを拒否する", "Full=1かつRead受理時にWriteを受理する"])],
    "DMA": [
        ("NORMAL", "Descriptor受理後、DMAは指定長の転送を開始する。", ["Descriptor受理後に指定長の転送を開始する"]),
        ("EXCEPTION", "Abort受理後は新規Burstを発行しない。発行済みBurstの応答は回収する。",
         ["Abort受理後に新規Burstを発行しない", "発行済みBurstの応答を回収する"]),
        ("GAP", "正常完了でDoneを立てる。Abort後のDoneは未定義。", ["正常完了でDoneを立てる"]),
        ("CONFLICT", "Abort中はDone=0とする。Abort中に全応答が戻るとDone=1とする。",
         ["Abort中はDone=0とする", "Abort中に全応答が戻るとDone=1とする"])],
    "NoC": [
        ("NORMAL", "Creditが正なら送信を許可する。", ["Creditが正なら送信を許可する"]),
        ("EXCEPTION", "Credit=0では送信を禁止する。ResetでCreditを初期値へ戻す。",
         ["Credit=0で送信を禁止する", "ResetでCreditを初期化する"]),
        ("GAP", "同優先度の要求が一つならGrantする。複数要求の選択順は未定義。",
         ["同優先度の要求が一つならGrantする"]),
        ("CONFLICT", "競合時は最小Port番号を選ぶ。同じ競合時は最大Port番号を選ぶ。",
         ["競合時に最小Port番号を選ぶ", "競合時に最大Port番号を選ぶ"])],
    "Cache": [
        ("NORMAL", "Hit時は保持データを返す。", ["Hit時に保持データを返す"]),
        ("EXCEPTION", "DirtyなLineのEvict前にWritebackを発行する。", ["Dirty LineのEvict前にWritebackを発行する"]),
        ("GAP", "Miss時はRefillを要求する。Refill失敗時の再試行回数は未定義。",
         ["Miss時にRefillを要求する"]),
        ("CONFLICT", "Refill失敗時はRetryする。Refill失敗時はRetryを禁止する。",
         ["Refill失敗時にRetryする", "Refill失敗時にRetryを禁止する"])],
    "AXI": [
        ("NORMAL", "VALIDとREADYが同じCycleで1なら転送成立とする。", ["VALIDかつREADYで転送成立とする"]),
        ("EXCEPTION", "VALID=1かつREADY=0の間、送信側はPayloadを保持する。",
         ["VALID=1かつREADY=0の間Payloadを保持する"]),
        ("GAP", "Write応答はAddressとData受理後に返す。順序の追加制約は未定義。",
         ["AddressとDataの受理後にWrite応答を返す"]),
        ("CONFLICT", "同一IDは受理順に応答する。同一IDの後続応答を先に返す。",
         ["同一IDは受理順に応答する", "同一IDの後続応答を先に返す"])],
    "CSR": [
        ("NORMAL", "RWレジスタはWrite受理時に書込値を保持する。", ["RWレジスタはWrite受理時に書込値を保持する"]),
        ("EXCEPTION", "ROフィールドへのWriteは値を変更しない。", ["ROフィールドへのWriteで値を変更しない"]),
        ("GAP", "W1Cへ1を書いたビットをClearする。HW Setとの同時発生は未定義。",
         ["W1Cへ1を書いたビットをClearする"]),
        ("CONFLICT", "同時HW SetとSW ClearではSetを優先する。同条件でClearを優先する。",
         ["同時HW SetとSW ClearでSetを優先する", "同条件でClearを優先する"])],
    "CDC": [
        ("NORMAL", "同期器出力は宛先Clockの立上りで更新する。", ["同期器出力は宛先Clock立上りで更新する"]),
        ("EXCEPTION", "Reset中は同期器出力を0にする。解除後の最初の更新は宛先Clock立上りとする。",
         ["Reset中は同期器出力を0にする", "解除後は宛先Clock立上りで更新する"]),
        ("GAP", "Gray Counterは各更新で1bitだけ変化する。複数更新を飛ばした観測値は未定義。",
         ["Gray Counterは各更新で1bitだけ変化する"]),
        ("CONFLICT", "Pulse間隔は最低3周期とする。同じPulseを2周期間隔で許可する。",
         ["Pulse間隔は最低3周期とする", "Pulseを2周期間隔で許可する"])],
    "Power": [
        ("NORMAL", "電源遮断前にIsolationを有効にする。", ["電源遮断前にIsolationを有効にする"]),
        ("EXCEPTION", "Retention対象の状態を保存してから電源を遮断する。",
         ["Retention状態の保存後に電源を遮断する"]),
        ("GAP", "復電後にRetentionを復元する。復元失敗時の動作は未定義。",
         ["復電後にRetentionを復元する"]),
        ("CONFLICT", "Isolation解除は復元完了後とする。復元完了前に解除する。",
         ["復元完了後にIsolationを解除する", "復元完了前にIsolationを解除する"])],
    "IRQ": [
        ("NORMAL", "Mask=0かつPending=1ならIRQを通知する。", ["Mask=0かつPending=1ならIRQを通知する"]),
        ("EXCEPTION", "Mask=1では通知を抑止する。Pendingは保持する。",
         ["Mask=1で通知を抑止する", "Mask=1でもPendingを保持する"]),
        ("GAP", "ClearでPendingを0にする。Clearと新規IRQの同時動作は未定義。",
         ["ClearでPendingを0にする"]),
        ("CONFLICT", "Clearと新規IRQが同時ならPending=1とする。同条件でPending=0とする。",
         ["同時ならPending=1とする", "同条件でPending=0とする"])],
    "Memory": [
        ("NORMAL", "Read受理後、指定Bankからデータを読む。", ["Read受理後に指定Bankからデータを読む"]),
        ("EXCEPTION", "Refresh中は対象BankへのReadを受理しない。", ["Refresh中は対象BankへのReadを拒否する"]),
        ("GAP", "Refresh完了後にReadを許可する。他Bankへの同時Readは未定義。",
         ["Refresh完了後にReadを許可する"]),
        ("CONFLICT", "Refresh中は全Bankを停止する。Refresh中も他Bankは動作を継続する。",
         ["Refresh中は全Bankを停止する", "Refresh中も他Bankは動作を継続する"])],
}
