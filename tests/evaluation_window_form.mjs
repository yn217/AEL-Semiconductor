import assert from 'node:assert/strict'
import {evaluationWindowSpec,windowStatusLabel} from '../viewer/features/contracts/evaluation-window.mjs'

const full={process:'tt',voltage:'0.8V',temperature:'25C',clockRef:'clk0',frequency:'1GHz',load:'burst',
  environment:'soc',warmup:'10us',start:'0',end:'100us',includeIncomplete:'false'}
const sent=JSON.parse(JSON.stringify(evaluationWindowSpec(full)))
assert.deepEqual(sent,{pvt:{process:'tt',voltage:'0.8V',temperature:'25C'},clock:{clockRef:'clk0',frequency:'1GHz'},
  load:'burst',environment:'soc',measurement:{warmup:'10us',start:'0',end:'100us',includeIncomplete:false}})

const empty=JSON.parse(JSON.stringify(evaluationWindowSpec(Object.fromEntries(Object.keys(full).map(k=>[k,'  ' ])))))
assert.deepEqual(empty,{pvt:{},clock:{},measurement:{}})

assert.equal(evaluationWindowSpec({includeIncomplete:'true'}).measurement.includeIncomplete,true)
assert.equal(evaluationWindowSpec({includeIncomplete:''}).measurement.includeIncomplete,undefined)

assert.equal(windowStatusLabel(undefined),'評価区間: 未指定')
assert.equal(windowStatusLabel({fixed:false,missing:['load','measurement.end']}),
  '評価区間: 未固定 (load, measurement.end)')
assert.equal(windowStatusLabel({fixed:true,key:'abc'}),'評価区間: 固定 (abc)')

console.log('evaluation_window_form: ok')
