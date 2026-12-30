import assert from 'node:assert/strict'
import {patternHandoff} from '../viewer/features/verification-plan/pattern-handoff.mjs'

const pattern={id:'VP-A',revision:2,lifecycle:'approved',profiles:['P'],requirements:['REQ-A'],
  stimulus:[{id:'S1',event:'edge',action:'read',repeat:1}],
  expected:[{id:'C1',stimulusRef:'S1',timing:'edge',expected:'hold',observables:['ptr'],obligationRefs:['O1']}]}
const options={profileId:'P',obligations:{O1:{lifecycle:'approved',applicability:'applicable',profileId:'P'}}}
const transfer=patternHandoff(pattern,options)
assert.equal(transfer.ready,true)
assert.equal(transfer.package.execution,'not_run')
assert.equal(transfer.package.implementation,'unverified')
assert.equal(patternHandoff(pattern,{...options,dirty:true}).package,null)
assert.equal(patternHandoff(pattern,{...options,profileId:'other'}).ready,false)
const incomplete=structuredClone(pattern)
incomplete.expected[0].timing='TBD'
assert.match(patternHandoff(incomplete,options).issues.join(),/観測時点/)
assert.equal(patternHandoff(pattern,{...options,obligations:{}}).ready,false)
const invalid=structuredClone(pattern)
invalid.stimulus[0].repeat=0
assert.equal(patternHandoff(invalid,options).ready,false)
invalid.stimulus[0].repeat=1;invalid.stimulus.push({...invalid.stimulus[0]})
assert.equal(patternHandoff(invalid,options).ready,false)
