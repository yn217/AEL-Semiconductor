import assert from 'node:assert/strict'
import {buildDecisionCsv,buildTwoAxisMatrix,formatDecisionCsvCell,rowHasGap,collectDecisionExport,collectDecisionMatrix,streamDecisionExport,interruptionMessage} from '../viewer/decision-preview.mjs'

assert.equal(formatDecisionCsvCell('plain'),'plain')
assert.equal(formatDecisionCsvCell(null),'')
assert.equal(formatDecisionCsvCell('=1+1'),"'=1+1")
assert.equal(formatDecisionCsvCell('+cmd'),"'+cmd")
assert.equal(formatDecisionCsvCell('-1'),"'-1")
assert.equal(formatDecisionCsvCell('@SUM(A1)'),"'@SUM(A1)")
assert.equal(formatDecisionCsvCell('\tfoo'),"'\tfoo")
assert.equal(formatDecisionCsvCell('\rbar'),'"\'\rbar"')
assert.equal(formatDecisionCsvCell('a,b'),'"a,b"')
assert.equal(formatDecisionCsvCell('a"b'),'"a""b"')
assert.equal(formatDecisionCsvCell('=a,b'),'"\'=a,b"')

const definedRow={
  id:'DC-1',
  selections:{rst:'1',wr:'1'},
  cells:[
    {outputId:'wr_accept',specificationState:'defined',expectationCandidates:[{kind:'literal',value:{type:'integer',value:'1'}}]},
    {outputId:'rd_accept',specificationState:'defined',expectationCandidates:[{kind:'literal',value:{type:'integer',value:'0'}}]},
  ],
}
const gapRow={
  id:'DC-2',
  selections:{rst:'1',wr:'=bad'},
  cells:[
    {outputId:'wr_accept',specificationState:'needs_review',expectationCandidates:[{kind:'expression',text:'@ref, "quoted"'}]},
    {outputId:'rd_accept',specificationState:'unknown',expectationCandidates:[]},
  ],
}
assert.equal(rowHasGap(definedRow),false)
assert.equal(rowHasGap(gapRow),true)

const csv=buildDecisionCsv(['rst','wr'],['wr_accept','rd_accept'],[definedRow,gapRow])
assert.ok(csv.startsWith('\ufeff'))
const lines=csv.slice(1).trimEnd().split('\r\n')
assert.equal(lines[0],'caseId,rst,wr,wr_accept:state,wr_accept:expectation,rd_accept:state,rd_accept:expectation,hasGap')
assert.equal(lines[1],'DC-1,1,1,defined,integer: 1,defined,integer: 0,false')
assert.equal(lines[2],'DC-2,1,\'=bad,needs_review,"\'@ref, ""quoted""",unknown,,true')

const matrix=buildTwoAxisMatrix([definedRow,gapRow],'rst','wr','wr_accept')
assert.deepEqual(matrix.rowValues,['1'])
assert.deepEqual(matrix.colValues,['1','=bad'])
assert.equal(matrix.cells.get('1\x001').count,1)
assert.equal(matrix.cells.get('1\x001').gapCount,0)
assert.equal(matrix.cells.get('1\x00=bad').gapCount,1)
assert.deepEqual(matrix.cells.get('1\x00=bad').states,{needs_review:1})

console.log('Decision preview: PASS')
const signal=new AbortController().signal
const chunks=[],streamCursors=[]
const streamed=await streamDecisionExport(async(cursor,size,gaps)=>{
  streamCursors.push(cursor)
  assert.equal(size,100n);assert.equal(gaps,true)
  return {axes:['rst','wr'],outputs:['wr_accept','rd_accept'],total:'1200',
    rows:cursor===0n?[definedRow]:cursor===1000n?[]:[gapRow],
    next:cursor===0n?'100':cursor===100n?'1000':null}
},async chunk=>{chunks.push(chunk)},true,signal)
assert.deepEqual(streamCursors,[0n,100n,1000n])
assert.equal(chunks.join(''),csv)
assert.deepEqual(streamed,{scanned:1200n,total:1200n,count:2n})
await assert.rejects(()=>streamDecisionExport(async()=>({
  axes:[],outputs:[],total:'5',rows:[],next:'0'
}),async()=>assert.fail('invalid page written'),true,signal))
const streamCancel=new AbortController()
await assert.rejects(()=>streamDecisionExport(async()=>({
  axes:[],outputs:[],total:'2',rows:[],next:'1'
}),async()=>streamCancel.abort(),true,streamCancel.signal))
const cursors=[]
const sparse=await collectDecisionExport(async(cursor,size,gaps)=>{
  cursors.push(cursor);assert.equal(gaps,true);assert.ok(size<=100n)
  return {axes:['rst'],outputs:['wr'],total:'1500',rows:cursor===0n?[]:[gapRow],
    next:cursor===0n?'1000':null}
},true,signal)
assert.deepEqual(cursors,[0n,1000n])
assert.deepEqual(sparse.rows,[gapRow])
assert.equal(sparse.complete,true)
assert.equal(sparse.scanned,1500n)
const partial=await collectDecisionExport(async cursor=>({
  axes:[],outputs:[],total:'20000',rows:[],next:String(cursor+1000n)
}),true,signal)
assert.equal(partial.complete,false)
assert.equal(partial.scanned,10000n)
await assert.rejects(()=>collectDecisionExport(async()=>({
  axes:[],outputs:[],total:'5',rows:[],next:'0'
}),true,signal))
const canceled=new AbortController();canceled.abort()
await assert.rejects(()=>collectDecisionExport(()=>{throw Error('unexpected fetch')},true,canceled.signal))
const aggregate=await collectDecisionMatrix(async cursor=>({
  total:'3',rows:cursor===0n?[definedRow]:[gapRow,{...definedRow,id:'DC-3'}],
  next:cursor===0n?'1':null,anchors:{source:'page-'+cursor}
}),{rowAxis:'rst',colAxis:'wr',outputId:'wr_accept',signal})
assert.deepEqual(aggregate.colValues,['1','=bad'])
assert.equal(aggregate.cells.get('1\x001').count,2)
assert.equal(aggregate.cells.get('1\x00=bad').gapCount,1)
assert.equal(aggregate.cells.get('1\x00=bad').anchors.source,'page-1')
assert.equal(aggregate.complete,true)
const bounded=await collectDecisionMatrix(async cursor=>({
  total:'20000',rows:[],next:String(cursor+1000n)
}),{rowAxis:'rst',colAxis:'wr',outputId:'wr_accept',signal})
assert.equal(bounded.complete,false)
assert.equal(bounded.scanned,10000n)
const resumed=await collectDecisionMatrix(async cursor=>({
  total:'20000',rows:[],next:cursor+1000n===20000n?null:String(cursor+1000n)
}),{rowAxis:'rst',colAxis:'wr',outputId:'wr_accept',signal,start:10000n})
assert.equal(resumed.start,10000n)
assert.equal(resumed.scanned,20000n)
assert.equal(resumed.complete,true)
await assert.rejects(()=>collectDecisionMatrix(async()=>({total:'2',rows:[],next:'0'}),
  {rowAxis:'rst',colAxis:'wr',outputId:'wr_accept',signal}))

{
  const ac=new AbortController()
  const written=[]
  let err
  try{
    await streamDecisionExport(async cursor=>{
      if(cursor===100n)ac.abort()
      return {total:'350',axes:['rst'],outputs:[],rows:[],next:String(cursor+100n)}
    },c=>written.push(c),false,ac.signal)
  }catch(e){err=e}
  assert.equal(err.name,'AbortError')
  assert.equal(err.progress.scanned,100n)
  assert.equal(err.progress.total,350n)
  assert.match(err.message,/未評価: 101–350 行（250 行）/)
  assert.match(interruptionMessage(0n,null,0n),/全範囲/)
  const ac2=new AbortController();ac2.abort()
  await assert.rejects(()=>collectDecisionExport(async()=>({}),false,ac2.signal),e=>e.progress.total===null)
}
