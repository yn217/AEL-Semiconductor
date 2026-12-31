import assert from 'node:assert/strict'
import {omittedAtCursor,valueAt,signalEvents,adjacentChange,createWaveCursorReader,withUnobservedCutoff} from '../viewer/features/waveform/waveform-values.mjs'
const afterRecord=withUnobservedCutoff({signals:[{initial:'0',changes:[['5','1']],unobservedFrom:11,validBefore:null}]}).signals[0]
assert.equal(valueAt(afterRecord,10n),'1')
assert.equal(valueAt(afterRecord,11n),null)
assert.equal(valueAt(afterRecord,20n),null)
const earlierCut=withUnobservedCutoff({signals:[{initial:'0',changes:[['5','1']],unobservedFrom:11,validBefore:'8'}]}).signals[0]
assert.equal(earlierCut.validBefore,'8')
const unrecorded=withUnobservedCutoff({signals:[{initial:null,changes:[],unobservedFrom:20,validBefore:null}]}).signals[0]
assert.equal(valueAt(unrecorded,20n),null)
assert.deepEqual(signalEvents(afterRecord,8n,20n),[['8','1'],['11',null],['20',null]])
const observed=withUnobservedCutoff({signals:[{initial:'0',changes:[['5','1']],unobservedFrom:null,validBefore:null}]}).signals[0]
assert.equal(valueAt(observed,20n),'1')
const signal={initial:null,changes:[['5','0'],['10','1'],['10','x'],['9223372036854775807','z']]}
for(const [tick,expected] of [[0n,null],[5n,'0'],[9n,'0'],[10n,'x'],[9223372036854775807n,'z']])
  assert.equal(valueAt(signal,tick),expected)
assert.equal(valueAt({initial:'1',changes:[]},0n),'1')
const gap={initial:'1',changes:[['12',null],['20',null],['23','0']]}
assert.equal(valueAt(gap,11n),'1')
assert.equal(valueAt(gap,21n),null)
assert.equal(valueAt(gap,23n),'0')
const truncated={initial:'0',changes:[['5','1'],['10','0']],validBefore:'10'}
assert.equal(valueAt(truncated,9n),'1')
assert.equal(valueAt(truncated,10n),null)
assert.deepEqual(signalEvents(truncated,0n,20n),[['0','0'],['5','1'],['10',null],['20',null]])
assert.deepEqual(signalEvents(truncated,7n,15n),[['7','1'],['10',null],['15',null]])
assert.deepEqual(signalEvents(truncated,12n,20n),[['12',null],['20',null]])
assert.deepEqual(signalEvents(signal,10n,20n),[['10','0'],['10','1'],['10','x'],['20',null]])
let reads=0
const many=new Proxy(Array.from({length:100000},(_,i)=>[String(i),String(i%2)]),{
  get(target,key,receiver){if(/^\d+$/.test(String(key)))reads++;return Reflect.get(target,key,receiver)}
})
assert.deepEqual(signalEvents({initial:null,changes:many},99995n,99997n),
  [['99995','0'],['99995','1'],['99996','0'],['99997','1'],['99997',null]])
assert.ok(reads<30,`Expected logarithmic lookup, got ${reads} reads`)
const signals=[truncated,{initial:null,changes:[['3','1'],['12','0'],['9223372036854775807','1']]}]
assert.equal(adjacentChange(signals,3n,1,0n,20n),5n)
assert.equal(adjacentChange(signals,11n,-1,0n,20n),5n)
assert.equal(adjacentChange(signals,5n,1,0n,20n),12n)
assert.equal(adjacentChange(signals,12n,1,0n,20n),null)
assert.equal(adjacentChange(signals,12n,1,0n,9223372036854775807n),9223372036854775807n)
const readCursor=createWaveCursorReader()
for(const s of [signal,gap,truncated,{initial:null,changes:[]}]){
  for(const tick of [0n,5n,6n,9n,10n,11n,12n,21n,23n,9223372036854775807n,9n,0n])
    assert.equal(readCursor(s,tick),valueAt(s,tick))
}
let cursorReads=0
const sparse={initial:'0',changes:new Proxy(Array.from({length:100000},(_,i)=>
  [String(i*100),String(i%2)]),{get(target,key,receiver){
  if(/^\d+$/.test(String(key)))cursorReads++
  return Reflect.get(target,key,receiver)
}})}
assert.equal(readCursor(sparse,9999901n),'1')
const initialReads=cursorReads
for(let i=2;i<90;i++)assert.equal(readCursor(sparse,9999900n+BigInt(i)),'1')
assert.equal(cursorReads,initialReads,'cursor movement inside an interval must not rescan')
console.log('Waveform cursor values: PASS')

const lanes=Array.from({length:1000},(_,i)=>({id:i,validBefore:String((i*37)%100),
  unobservedFrom:i%3===0?String(60+i%40):null}))
const overview={truncated:true,recordEnd:'100',signals:lanes}
for(let tick=0n;tick<=101n;tick++){
  const expected=tick>100n?[]:lanes.filter(s=>tick>=BigInt(s.validBefore)&&
    (s.unobservedFrom===null||tick<BigInt(s.unobservedFrom)))
  assert.deepEqual(omittedAtCursor(overview,tick),expected)
}
let cutoffReads=0
const sparseOverview={truncated:true,recordEnd:'100',signals:Array.from({length:10000},()=>({
  get validBefore(){cutoffReads++;return '90'}
}))}
omittedAtCursor(sparseOverview,0n)
const initialCutoffReads=cutoffReads
for(let tick=0n;tick<90n;tick++)assert.equal(omittedAtCursor(sparseOverview,tick).length,0)
assert.equal(cutoffReads,initialCutoffReads,'cursor queries should reuse the cutoff index')
