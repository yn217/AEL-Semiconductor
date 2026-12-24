# 仮検証パタン（評価用・docs/42 9.5）

## VP-MEM-01 same-address old-data
write 0x34 を old=0x12 のアドレスへ書く同サイクルに同アドレスをreadし、read=0x12 を期待する。
