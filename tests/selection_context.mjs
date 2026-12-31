import assert from 'node:assert/strict'
import {createSelectionContext,describeSelection} from '../viewer/state/selection-context.mjs'

const c=createSelectionContext({project:'P',profile:'F',revisionId:'R'})
c.select('Requirement','REQ-A')
const a=c.begin('source')
c.select('Requirement','REQ-B')
c.select('Requirement','REQ-A')
assert.equal(c.accepts(a),false)
const b=c.begin('source'), newer=c.begin('source')
assert.equal(c.accepts(b),false)
assert.equal(c.accepts(newer),true)
c.mode('pattern')
assert.equal(c.accepts(newer),false)
assert.equal(describeSelection(c.value()),'F · REQ-A')
const old=c.value(), span=Object.freeze({startLine:3,endLine:4})
const pane=c.pane('rtl','Artifact','RTL-A',span)
assert.equal(pane.panes.rtl.id,'RTL-A')
assert.equal(old.panes.rtl,undefined)
assert.equal(c.select('Requirement','REQ-B').panes.rtl,undefined)

// Re-selecting the same target preserves pane position and in-flight work.
c.pane('rtl','Artifact','RTL-B',span)
const same=c.begin('rtl',{pane:'rtl'})
const revision=c.value().revision
assert.equal(c.select('Requirement','REQ-B').revision,revision)
assert.equal(c.value().panes.rtl.id,'RTL-B')
assert.equal(c.accepts(same),true)
assert.equal(c.select('Component','REQ-B').panes.rtl,undefined)
assert.equal(c.accepts(same),false)

// Reverse completion must never revive an earlier selection, including A→B→A.
{
  const context=createSelectionContext({project:'fifo',profile:'default',revisionId:'S1'})
  const tickets=[]
  for(let i=0;i<100;i++){
    const id=i%2===0?'REQ-A':'REQ-B'
    context.select('Requirement',id)
    tickets.push(context.begin('source',{target:id,scope:'source-read'}))
  }
  const applied=[]
  for(let i=tickets.length-1;i>=0;i--)
    if(context.finish(tickets[i],'ok',{sequence:i}))applied.push(i)
  assert.deepEqual(applied,[99])
  assert.equal(context.view('source').data.sequence,99)
}

// Temporal selections retain their exact domain, phase and timebase across history.
{
  const ctx=createSelectionContext({project:'P',profile:'F',snapshotId:'S',revisionId:'S'})
  ctx.select('Requirement','REQ-A')
  const event={snapshotId:'S',profileId:'F',eventId:'EV-1',instanceId:'u0',domainId:'clk',
    origin:'observed',localEdge:10,phase:'sampled',absoluteTime:{tick:100,unit:'ps',base:'run1'}}
  ctx.setTemporal({...event,runId:'RUN-1'})
  assert.equal(ctx.value().temporal.runId,'RUN-1')
  assert.equal(ctx.setTemporal({...event,runId:''}).temporal.runId,'RUN-1')
  const saved=ctx.checkpoint()
  assert.equal(ctx.setTemporal({...event,domainId:'clk2',snapshotId:'other'}).temporal.domainId,'clk')
  assert.equal(ctx.setTemporal({...event,absoluteTime:{tick:100,unit:'ps'}}).temporal.absoluteTime.base,'run1')
  ctx.select('Requirement','REQ-B')
  assert.equal(ctx.value().temporal,null)
  assert.equal(ctx.restore(saved),true)
  assert.equal(ctx.value().temporal.absoluteTime.base,'run1')
  assert.equal(ctx.restore({...saved,temporal:{...event,profileId:'other'}}),false)
}

// Temporal selections must respect the active instance and clock domain.
{
  const ctx=createSelectionContext({project:'P',profile:'F',snapshotId:'S',temporalScope:{instanceId:'u0',domainId:'clk'}})
  const event={snapshotId:'S',profileId:'F',eventId:'E',instanceId:'u0',domainId:'clk',origin:'observed',localEdge:1}
  ctx.setTemporal(event)
  assert.equal(ctx.setTemporal({...event,instanceId:'u1'}).temporal.instanceId,'u0')
  assert.equal(ctx.setTemporal({...event,domainId:'clk2'}).temporal.domainId,'clk')
}

// Permission scopes must have a stable identity across requests and revocation.
{
  const ctx=createSelectionContext({project:'P',profile:'F',snapshotId:'S'})
  assert.throws(()=>ctx.begin('source',{scope:{role:'reader'}}))
  assert.throws(()=>ctx.revoke({role:'reader'}))
  const ticket=ctx.begin('source',{scope:'reader'})
  assert.throws(()=>ctx.begin('source',{range:{ids:Array(9000).fill('x')}}))
  assert.equal(ctx.accepts(ticket),true)
  ctx.revoke('reader')
  assert.equal(ctx.finish(ticket,'ok','secret'),false)
  assert.throws(()=>ctx.begin('source',{scope:'reader'}))
}
