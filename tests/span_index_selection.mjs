import assert from 'node:assert/strict'
import {buildSpanIndexes,anchorsInSelection,selectionAnchorPage} from '../viewer/rendering/span-index.js'

let reads=0
function anchor(id,startLine,startColumn,endLine,endColumn){
  const span={startLine,startColumn,endLine,endColumn}
  return {id,kind:'Anchor',valid:true,artifact:'SPEC',
    get snapshot(){reads++;return {span}}}
}
const rows=Array.from({length:10000},(_,i)=>anchor('A'+i,i+1,2,i+1,5))
rows.push(anchor('LONG',1,1,10000,1),anchor('BOUNDARY',9000,2,9001,1))
const index=buildSpanIndexes(rows).get('SPEC')
const ids=(a,b,c,d)=>[...anchorsInSelection(index,a,b,c,d)].map(x=>x.id).sort()
reads=0
assert.deepEqual(ids(9999,3,9999,4),['A9998','LONG'])
assert.ok(reads<100,'unrelated intervals must be pruned')
assert.deepEqual(ids(9001,1,9001,2),['LONG'])
assert.deepEqual(ids(9000,4,9001,3),['A8999','A9000','BOUNDARY','LONG'])
assert.deepEqual(ids(1,2,1,2),[])
assert.deepEqual([...anchorsInSelection(null,1,1,1,2)],[])

for(const [first,column,last,endColumn] of [[1,1,10001,1],[8999,3,9002,2],[9001,1,9001,4],[1,1,1,3]]){
  const expected=[...anchorsInSelection(index,first,column,last,endColumn)]
  for(const start of [0,1,20,100,9999,10001]){
    const page=selectionAnchorPage(index,first,column,last,endColumn,start,20)
    assert.equal(page.total,expected.length)
    assert.deepEqual(page.items,expected.slice(start,start+20))
  }
}
reads=0
const wide=selectionAnchorPage(index,1,1,10001,1,8000,20)
assert.equal(wide.total,10002)
assert.equal(wide.items.length,20)
assert.ok(reads<200,'wide selections must count covered subtrees without scanning')

// Dense single-line anchors should not require a full scan per selection.
const dense=buildSpanIndexes(Array.from({length:20000},(_,i)=>
  anchor('D'+i,7,i*3+1,7,i*3+3))).get('SPEC')
selectionAnchorPage(dense,7,1,7,4) // initialize the lazy column bounds
reads=0
const densePage=selectionAnchorPage(dense,7,30001,7,45001,4900,20)
assert.equal(densePage.total,5000)
assert.deepEqual(densePage.items.map(a=>a.id),Array.from({length:20},(_,i)=>'D'+(14900+i)))
assert.ok(reads<300,'dense single-line pages must prune unrelated columns')
const crossing=buildSpanIndexes(Array.from({length:1000},(_,i)=>{
  const line=6+i%3, col=1+(i*37)%100
  return anchor('C'+i,line,col,line+(i%4===0?2:0),i%4===0?1:col+2)
})).get('SPEC')
for(const col of [1,20,50,90]){
  const expected=crossing.items.filter(a=>{
    const s=a.snapshot.span
    return (s.startLine<7||s.startLine===7&&s.startColumn<col+5)&&
      (s.endLine>7||s.endLine===7&&s.endColumn>col)
  })
  const page=selectionAnchorPage(crossing,7,col,7,col+5,15,20)
  assert.equal(page.total,expected.length)
  assert.deepEqual(page.items,expected.slice(15,35))
}

let seed=17
const random=n=>{seed=(seed*1664525+1013904223)>>>0;return seed%n}
const mixed=Array.from({length:600},(_,i)=>{
  const line=random(50)+1,col=random(20)+1,extra=random(5)
  return anchor('M'+i,line,col,line+extra,extra?random(20)+1:col+random(5)+1)
})
const mixedIndex=buildSpanIndexes(mixed).get('SPEC')
const before=(a,b)=>a[0]<b[0]||a[0]===b[0]&&a[1]<b[1]
for(let i=0;i<150;i++){
  const first=random(50)+1,column=random(20)+1,last=first+random(8),endColumn=random(20)+1
  const begin=[first,column],end=[last,endColumn],start=random(100)
  const expected=before(begin,end)?mixedIndex.items.filter(a=>{
    const s=a.snapshot.span
    return before([s.startLine,s.startColumn],end)&&before(begin,[s.endLine,s.endColumn])
  }):[]
  const actual=selectionAnchorPage(mixedIndex,first,column,last,endColumn,start,13)
  assert.equal(actual.total,expected.length)
  assert.deepEqual(actual.items,expected.slice(start,start+13))
}

// Coordinates beyond uint32 retain exact selection behavior in the fallback.
const largeColumn=2**32+10
const large=Array.from({length:200},(_,i)=>anchor('L'+i,7,largeColumn+i*2,7,largeColumn+i*2+2))
const largeIndex=buildSpanIndexes(large).get('SPEC')
const largePage=selectionAnchorPage(largeIndex,7,largeColumn+100,7,largeColumn+110)
assert.equal(largePage.total,5)
assert.deepEqual(largePage.items.map(a=>a.id),['L50','L51','L52','L53','L54'])
const hugeLine=2**31+20
const hugeIndex=buildSpanIndexes([anchor('H',hugeLine,1,hugeLine+2,4)]).get('SPEC')
assert.equal(selectionAnchorPage(hugeIndex,hugeLine+1,1,hugeLine+1,2).total,1)
