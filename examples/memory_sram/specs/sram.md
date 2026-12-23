# 仮SRAM仕様（評価用・docs/42 9.5）

評価用の仮仕様であり、製品仕様ではない。

## MEM-SPEC-01 構成
深さ8、幅8bit、write port w0 と read port r0 は同一clock domain clkA。

## MEM-SPEC-02 同一アドレス同時read/write
同一アドレスを同一サイクルでread/writeした場合、read dataはwrite前の値（old-data）を返す。

## MEM-SPEC-03 範囲外アドレス
アドレス8以上のアクセスはエラーとする。
