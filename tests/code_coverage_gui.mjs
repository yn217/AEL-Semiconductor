import assert from 'node:assert/strict'
import {buildCoverageView,jumpTarget,validSpan} from '../viewer/features/coverage/code-coverage.mjs'
const sp=(s,e=s,a='rtl/f.sv')=>[{artifactRef:a,startLine:s,endLine:e}]
const R=(id,metricKind,s,extra={})=>({id,metricKind,instanceRef:'top.u',artifactRef:'rtl/f.sv',sourceSpans:sp(s),...extra})
const report={runId:'r1',snapshot:'S',profile:'P',regions:[
  R('l1','line',1),R('l2','line',2),R('b1','branch',3,{branchOutcome:'true'}),R('b2','branch',3,{branchOutcome:'false'}),
  R('t1','toggle',4,{toggleDirection:'0->1'}),R('f1','fsm',5,{fsmStateOrTransition:'IDLE->RUN'}),
  R('bad','line',99),R('x1','statement',6)],
 exclusions:[{id:'EX-1',approval:'approved',snapshotId:'S',profileId:'P',anchor:{artifactRef:'rtl/f.sv',startLine:4,endLine:4}}],
 measurements:[{regionRef:'l1',status:'measured',hitCount:3},{regionRef:'l2',status:'measured',hitCount:0},
  {regionRef:'b1',status:'measured',hitCount:1},{regionRef:'b2',status:'measured',hitCount:0},
  {regionRef:'t1',status:'excluded',exclusionRef:'EX-1'},{regionRef:'f1',status:'unmeasured'},
  {regionRef:'bad',status:'measured',hitCount:5},{regionRef:'x1',status:'measured',hitCount:1}]}
const ctx={snapshot:'S',profile:'P',lineCounts:{'rtl/f.sv':10},waiverIds:['EX-1']}
const v=buildCoverageView(report,ctx)
const top=v.rows.find(r=>r.path==='top'), u=v.rows.find(r=>r.path==='top.u')
assert.equal(top.cells.line.hit,1);assert.equal(top.cells.line.hit0,1);assert.equal(u.cells.line.unknown,1)
assert.equal(u.cells.line.percent,null)
assert.equal(u.cells.branch.percent,50);assert.equal(u.cells.statement.percent,100)
assert.equal(v.breakdown.branch.true.hit,1);assert.equal(v.breakdown.branch.false.hit0,1)
assert.equal(v.breakdown.toggle['0->1'].excluded,1);assert.equal(v.breakdown.fsm['IDLE->RUN'].unmeasured,1)
assert.equal(v.items.find(i=>i.id==='t1').exclusionRef,'EX-1')
assert.equal(v.items.find(i=>i.id==='f1').state,'unmeasured')
assert.equal(v.items.find(i=>i.id==='l2').state,'hit0')
assert.equal(v.items.find(i=>i.id==='bad').jump,null);assert.equal(v.gutter['rtl/f.sv'][99],undefined)
assert.equal(v.gutter['rtl/f.sv'][3].branch,'miss');assert.equal(v.gutter['rtl/f.sv'][1].line,'hit')
assert.equal(buildCoverageView(report,{...ctx,profile:'Q'}).rows.length,0)
assert.equal(buildCoverageView(report,{...ctx,snapshot:'T'}).rejected[0].reason,'snapshot-or-profile-mismatch')
const dup=buildCoverageView({...report,measurements:[...report.measurements,{regionRef:'l1',status:'measured',hitCount:9}]},ctx)
assert.equal(dup.rejected.some(r=>r.reason==='duplicate-measurement'),true)
assert.equal(dup.items.find(i=>i.id==='l1').state,'unknown');assert.equal(dup.items.find(i=>i.id==='l1').hitCount,null)
assert.equal(dup.items.find(i=>i.id==='l2').state,'hit0')
const same=buildCoverageView({...report,measurements:[...report.measurements,{regionRef:'l1',status:'measured',hitCount:3}]},ctx)
assert.equal(same.items.find(i=>i.id==='l1').state,'hit')
assert.equal(buildCoverageView({...report,measurements:[]},ctx).rows.find(r=>r.path==='top').cells.line.unmeasured,3)
assert.equal(validSpan({artifactRef:'a',startLine:0,endLine:1},{a:5}),false)
assert.equal(validSpan({artifactRef:'a',startLine:3,endLine:2},{a:5}),false)
assert.equal(validSpan({artifactRef:'a',startLine:1,endLine:1},{}),false)
assert.equal(jumpTarget({sourceSpans:[]},{}),null)
assert.deepEqual(jumpTarget(report.regions[0],ctx.lineCounts),{artifactRef:'rtl/f.sv',line:1})
for(const exclusions of [[],[{id:'EX-1',approval:'pending'}],[{id:'EX-1',approval:'rejected'}]]){
  const x=buildCoverageView({...report,exclusions},ctx).items.find(i=>i.id==='t1')
  assert.equal(x.state,'unknown')
}
assert.equal(v.items.find(i=>i.id==='t1').state,'excluded')
const tool=buildCoverageView({...report,measurements:report.measurements.map(m=>m.regionRef==='l2'?{...m,toolAttributes:{vendorFlag:1}}:m)},ctx)
assert.equal(tool.items.find(i=>i.id==='l2').state,'unknown')
assert.equal(tool.rows.find(r=>r.path==='top.u').cells.line.unknown,2)
const noWaiver=buildCoverageView({...report,exclusions:[{id:'NOPE',approval:'approved'}],measurements:report.measurements.map(m=>m.regionRef==='t1'?{...m,exclusionRef:'NOPE'}:m)},{...ctx,waiverIds:[]})
assert.equal(noWaiver.items.find(i=>i.id==='t1').state,'unknown');assert.equal(noWaiver.rows.find(r=>r.path==='top.u').cells.toggle.percent,null)
const multi=buildCoverageView({...report,regions:[{id:'m1',metricKind:'line',instanceRef:'top.u',sourceSpans:[{artifactRef:'rtl/f.sv',startLine:2,endLine:2},{artifactRef:'rtl/f.sv',startLine:4,endLine:4}]}],measurements:[{regionRef:'m1',status:'measured',hitCount:1}]},ctx)
assert.equal(multi.gutter['rtl/f.sv'][4].line,'hit');assert.equal(multi.gutter['rtl/f.sv'][2].line,'hit')
console.log('code coverage gui ok')
