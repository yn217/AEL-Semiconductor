# #322 / FSM組合せ探索

既存 FSM explorer、33〜35候補登録、09義務マッピングを版固定で接続。
state/event/reset/space/error、start/abort/reset、done/restart、自己遷移を既存生成器で扱う。
状態・出力・資源の期待は別々に保持し、未探索と根拠付き対象外を区別。
未実行候補を検証済みにはしない。

Windows / Python 3.10。
```powershell
$env:PYTHONPATH='src;.'
python -B -m unittest discover -s tests/unit -p test_fsm_exploration_preview.py
```

1件成功。実RTL実行・全域網羅・独立受入は未実施。
