import test from 'node:test'
import assert from 'node:assert/strict'
import {coherencyItemsForAnchor,renderCoherency} from '../viewer/features/contracts/coherency-contract.mjs'

const view={snapshotId:'S',profileId:'P',
  lines:[{lineRef:'L',rows:[{recordId:'LS',agentRef:'A',status:'observed',state:'W',sourceAnchorRefs:['SPEC','RTL']},
                            {recordId:'LS2',agentRef:'B',status:'observed',state:'R'}]}],
  timeline:[{agentRef:'A',ordered:[{recordId:'OP',kind:'write',lineRef:'L',time:1,status:'observed',
                                   sourceAnchorRefs:['RTL']}],unordered:[]}],
  litmus:[{litmusId:'LIT',sourceAnchorRefs:['PAT'],allowedOutcomes:[{r:1}],forbiddenOutcomes:[],
           results:[{observationId:'OBS',status:'pass',outcome:{r:1},sourceAnchorRefs:['PAT']}]}]}

class Element {
  constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.textContent=''}
  append(...nodes){this.children.push(...nodes)}
  replaceChildren(){this.children=[]}
}
const doc={createElement:tag=>new Element(tag)}
function descendants(n){return [n,...n.children.flatMap(descendants)]}

test('52-AT-04 explicit anchors link back to matching rows',()=>{
  const host=new Element('div'), jumps=[]
  renderCoherency(doc,host,view,{current:'S',jump:(id,kind)=>jumps.push([id,kind])})
  const button=descendants(host).find(n=>n.tag==='button'&&n.dataset.anchor==='RTL')
  assert.ok(button)
  button.onclick()
  assert.deepEqual(jumps,[['RTL','spec']])
  assert.deepEqual(coherencyItemsForAnchor(view,'RTL'),[{kind:'line-state',id:'LS'},{kind:'timeline',id:'OP'}])
  assert.deepEqual(coherencyItemsForAnchor(view,'PAT'),[{kind:'litmus',id:'OBS'}])
  assert.deepEqual(coherencyItemsForAnchor(view,'missing'),[])
  assert.deepEqual(coherencyItemsForAnchor(view,null),[])
})

test('52-AT-04 stale rows do not open current source',()=>{
  const host=new Element('div')
  renderCoherency(doc,host,view,{current:'OLD'})
  assert.ok(descendants(host).filter(n=>n.tag==='button').every(n=>n.disabled))
})
