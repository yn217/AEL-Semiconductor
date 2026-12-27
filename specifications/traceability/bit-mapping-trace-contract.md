# データ変換・Bit Mapping追跡契約 v0.51（EXT-114候補）
## 1. 範囲
38/75/89/92を補完。M3の静的mappingと有限trace、M4 AI候補。正式schema v1不変。構造依存、値の等価性、実測伝搬を別軸にする。
## 2. 正規化
89のsegment {sourceEndpointId,targetEndpointId,sourceLsbOffset,targetLsbOffset,length,order} を維持。offsetはpacked値の右端を0とする。単一次元[left:right]の宣言indexはright+offset*sign(left-right)、幅1はright。多次元は右端次元が最速、unpacked indexは別identity。未知幅、範囲外、異profileは拒否またはunknown。SVの式幅・signednessはfrontendのelaborated結果を使用し、代入先幅だけで推測しない。
## 3. Mapping契約
BitTransform {id,revision,profileId,instanceRef,inputRefs,outputRefs,kind,segments,conversionRefs,guardRefs,eventRelationRef,sourceAnchorRefs,quality}。kind=copy/slice/concat/permutation/replicate/extend/truncate/mux/compute/pack/unpack。segmentのtarget offset t+jはforwardならsource s+j、reverseならs+length-1-j。constantはconversion nodeの値、sign extensionは符号bit反復、zero extensionは定数0。truncationは削除されたsource範囲を保存。算術、shift動的、ECC、圧縮は一般の依存または別oracleであり直接copyと表示しない。
## 4. 検査
幅/型/参照/範囲→target coverage→重複driver/guard→合成→比較。対象bitの欠落を自動0やdont_careにしない。sourceの未使用は情報欠落候補であり意図的切詰めなら許容。複製は明示規則なら合法。MUXの排他的guardは承認済み条件で検査し、未知guardは候補集合。複数driverの解決はnet型に従い未対応はunknown。bit mapping同値は値の全般的等価性を証明しない。
## 5. 合成・探索
隣接segmentの中間offset交差を求め、方向を合成し元source/最終targetの対応を生成。逆方向は一対多を保持。定数/符号反復は別由来。guardの連言とevent関係を保存し、異domainやFF越えはv0.46契約なしにcycleを合成しない。循環はvisitedとSCCで停止、未探索範囲を明示。区間indexを優先し全bit展開は小規模oracleのみ。予算超過partial、未知経路を不存在と断定しない。
## 6. Bus変換
LaneLayout {laneWidth,laneCount,laneOrder,byteOrder,addressUnit,alignment,beatOrder,validByteRule}。Endianはアドレスとbyte位置の関係、bit reversalと別。32→64 packingは合成例として先着32bitを下位、次を上位とする（一般規則ではない）。transaction/beat相関、partial beat、byte enable、stall/reset/flushは明示契約。64→32 unpackingは順序と各beatの有効byteを定義。byte enableと比較maskを混同しない。無効laneでも保持義務はv0.49で独立評価。
## 7. 仕様比較
intent mappingとelaborated mappingを承認済みendpoint対応で比較。source/target offset、方向、定数、符号、guard、phase、beat相関の差を診断。動的indexは範囲候補、演算は依存のみ。実測値一致だけでmapping一致を証明しない。one-hot walking bitと全0/全1、符号境界、lane境界、非対称byte、stall/partial/resetを生成。有限ベクトルは一般の論理等価性証明ではない。
## 8. UI・結果
MappingFinding {contractRef,scopeDigest,sourceSelection,targetSelection,kind,certainty,status,guardRefs,eventRefs,sourceSpans,witnessRef}。元回路図を固定し選択bit経路のみ強調。入力/出力bit表、宣言indexとoffset切替、欠落/複製/反転/定数/演算を区別。原文jump、期待/RTL/実測別lane。cacheはsnapshot/profile/mappingDigest/adapterVersion/queryで固定。正式schema/API/DDL未確定。
## 9. 受入
合成の小規模2-state oracleと実SV解析を区別。独立gold、実RTL、4-state、動的index、複数beat実行未済。
