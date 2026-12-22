import assert from 'node:assert/strict'
import {parseTimingChart,timingWindow,timingDensity,timingClockDensity,timingValueAt,timingAdjacentChange,createTimingMarkers} from '../viewer/features/waveform/timing-chart.mjs'

// A pulse and unknown states in one pixel must survive summarization.
const denseSignal={type:'logic',changes:[['0','0'],['1','1'],['2','0'],['3','x'],['4','z'],['5','0'],['10','1']]}
assert.deepEqual(timingDensity(denseSignal,0,10,2),[
  {pixel:0,count:5,before:null,after:'z',hasX:true,hasZ:true},
  {pixel:1,count:2,before:'z',after:'1',hasX:false,hasZ:false}
])
assert.deepEqual(timingDensity(denseSignal,6,9,3),[])
assert.throws(()=>timingDensity(denseSignal,0,10,0))

const markers=createTimingMarkers(2)
const later=markers.add(4.5,'  read  ',12), earlier=markers.add(0,'reset',12)
assert.deepEqual(markers.list().map(m=>m.label),['reset','read'])
assert.equal(markers.add(13,'outside',12),null)
assert.equal(markers.add(1,'full',12),null)
assert.equal(markers.remove(later.id),true)
assert.equal(markers.remove(earlier.id),true)
assert.equal(markers.add(.25,'invalid',12),null)
markers.clear();assert.deepEqual(markers.list(),[])

const chart=parseTimingChart(JSON.stringify({formatVersion:2,signals:[
  {id:'req',name:'req',type:'binary',values:[{start:0,value:0},{start:4,value:1},{start:7,value:0}]},
  {id:'clk',type:'clock',generator:{period:2}},
  {id:'state',type:'state',values:[{start:2,value:'IDLE'}]}
]}))
assert.equal(chart.end,8)
assert.deepEqual(chart.unsupported,['clk'])
const window=timingWindow(chart.signals[0],3,8)
assert.equal(window.initial,'0')
assert.deepEqual(window.changes,[['4','1'],['7','0']])
assert.equal(timingWindow(chart.signals[0],0,8,2).validBefore,'7')
assert.equal(timingWindow(chart.signals[1],0,1).initial,null)
assert.throws(()=>parseTimingChart('{"formatVersion":3,"signals":[]}'))
assert.throws(()=>parseTimingChart(JSON.stringify({formatVersion:2,signals:[
  {id:'x',type:'binary',values:[{start:1,value:0},{start:1,value:1}]}
]})))
assert.throws(()=>timingWindow(chart.signals[0],5,3))
const clocks=parseTimingChart(JSON.stringify({formatVersion:2,timeline:{end:20},signals:[
  {id:'clk',type:'clock',generator:{start:0,period:3,duty:.5,phase:0,initial:0,
    polarity:'positive',suppressedPeriods:[1]},enable:[{start:9,value:0},{start:12,value:1}]},
  {id:'neg',type:'clock',generator:{start:0,period:2,duty:.5,phase:0,initial:1,polarity:'negative'}}
]}))
assert.equal(clocks.end,20)
assert.deepEqual(timingWindow(clocks.signals[0],0,15).changes,
  [['0','1'],['1.5','0'],['6','1'],['7.5','0'],['12','1'],['13.5','0'],['15','1']])
assert.deepEqual(timingWindow(clocks.signals[1],1,4).changes,[['1','1'],['2','0'],['3','1'],['4','0']])
assert.notEqual(timingWindow(clocks.signals[1],0,1000000000,3).validBefore,null)
assert.equal(timingValueAt(chart.signals[0],3.5),'0')
assert.equal(timingValueAt(chart.signals[1],1),null)
assert.equal(timingValueAt(clocks.signals[0],1.49),'1')
assert.equal(timingValueAt(clocks.signals[0],1.5),'0')
assert.equal(timingValueAt(clocks.signals[0],4),'0')
const typed=parseTimingChart(JSON.stringify({formatVersion:2,timeline:{end:16},signals:[
  {id:'logic',name:'display',type:'logic',source:{signalName:'scan_enable'},values:[{start:0,value:'X'}]},
  {id:'pulse',type:'pulse',values:[{start:0,value:0},{start:4,value:1},{start:5,value:0}]},
  {id:'event',type:'event',values:[{start:8,value:'rise'},{start:12,value:'fall'}]},
  {id:'note',type:'commentRow',title:'Note',body:'Text'}
]}))
assert.equal(typed.signals[0].source,'scan_enable')
assert.equal(timingValueAt(typed.signals[1],4),'1')
assert.equal(timingValueAt(typed.signals[2],8),'rise')
assert.equal(timingValueAt(typed.signals[2],9),null)
assert.equal(typed.notes[0].text,'Text')
const shifted=parseTimingChart(JSON.stringify({formatVersion:2,timeline:{end:24},signals:[
  {id:'shift',type:'clock',generator:{start:0,period:8,duty:.5,phase:4,initial:1,
    polarity:'negative',suppressedPeriods:[2]},enable:[{start:8,value:0},{start:16,value:1}]}
]})).signals[0]
assert.equal(timingValueAt(shifted,0),'1')
assert.equal(timingValueAt(shifted,4),'1') // source slot 1 is disabled
assert.equal(timingValueAt(shifted,12),'1') // source slot 2 is suppressed
assert.deepEqual(timingWindow(shifted,0,20).changes,[['0','1'],['20','0']])
const advanced=parseTimingChart(JSON.stringify({formatVersion:2,timeline:{end:16},signals:[
  {id:'shift',type:'clock',generator:{start:0,period:8,duty:.5,phase:4,initial:1,polarity:'negative'}}
]})).signals[0]
assert.equal(timingValueAt(advanced,4),'0')
assert.deepEqual(timingWindow(advanced,0,8).changes,[['0','1'],['4','0'],['8','1']])
const gated=parseTimingChart(JSON.stringify({formatVersion:2,timeline:{end:1000000000002},signals:[
  {id:'gated',type:'clock',generator:{start:0,period:2,duty:.5,phase:0,initial:0,polarity:'positive'},
    enable:[{start:0,value:0},{start:1000000000000,value:1}]}
]})).signals[0]
const gatedWindow=timingWindow(gated,0,1000000000002,8)
assert.deepEqual(gatedWindow.changes,[['1000000000000','1'],['1000000000001','0'],['1000000000002','1']])
assert.equal(gatedWindow.validBefore,null)
assert.deepEqual(timingWindow(gated,0,999999999998,1).changes,[])
assert.equal(timingWindow(gated,0,999999999998,1).validBefore,null)
assert.deepEqual(timingClockDensity(gated,0,999999999998,100),[])
assert.deepEqual(timingClockDensity(gated,0,1000000000002,100),[99])
console.log('Timing chart projection: PASS')
assert.equal(timingAdjacentChange(chart.signals[0],4,1),7)
assert.equal(timingAdjacentChange(chart.signals[0],4,-1),0)
assert.equal(timingAdjacentChange(chart.signals[0],0,-1),null)
for(const signal of [...clocks.signals,shifted,advanced]){
  const edges=timingWindow(signal,0,60,1000).changes.map(([t])=>Number(t))
  for(const [start,end,pixels] of [[0,60,13],[3,25,44],[0,5,3],[8,40,1]]){
    const expected=[]
    for(let pixel=0;pixel<pixels;pixel++){
      const left=start+(end-start)*(pixel/pixels),right=start+(end-start)*((pixel+1)/pixels)
      if(edges.some(t=>t>=left&&(t<right||pixel===pixels-1&&t===end)))expected.push(pixel)
    }
    assert.deepEqual(timingClockDensity(signal,start,end,pixels),expected)
  }
  for(let t=0;t<=40;t+=0.5){
    const previous=edges.filter(edge=>edge<t).at(-1)??null
    const next=edges.find(edge=>edge>t)??null
    assert.equal(timingAdjacentChange(signal,t,-1),previous)
    assert.equal(timingAdjacentChange(signal,t,1),next)
  }
}
