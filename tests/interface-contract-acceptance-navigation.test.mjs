import test from 'node:test'
import assert from 'node:assert/strict'
import {renderInterfaceContract} from '../viewer/features/contracts/interface-contract.mjs'

class Element {
  constructor(tag, doc) { this.tag=tag; this.ownerDocument=doc; this.children=[]; this.attrs={}; this.dataset={} }
  setAttribute(k,v) { this.attrs[k]=v }
  append(...nodes) { this.children.push(...nodes) }
  replaceChildren(...nodes) { this.children=nodes }
  querySelector() { return null }
}
const doc={createElement(tag) { return new Element(tag,this) }}
const context={snapshot:'S1',profile:'P1'}
function fixture() {
  return {id:'B1',context, sides:{spec:'available',rtl:'available',sva:'available'},
    endpoints:[{instance:'I1',port:'data',artifactId:'RTL1'},{instance:'I2',port:'data',artifactId:'RTL2'}],
    sources:{spec:[{anchorRef:'SPEC1'},{anchorRef:'SPEC2'}],sva:[{anchorRef:'SVA1'},{anchorRef:'SVA2'}]}}
}

test('IF-AT-07 both endpoints and source anchors reach the selection callback', () => {
  const root=doc.createElement('root'), calls=[]
  renderInterfaceContract(root,{status:'available',items:[fixture()]},context,s=>calls.push(s))
  const row=root.children[0], role=name=>row.children.find(e=>e.attrs['data-role']===name)
  role('spec').onclick()
  const specs=row.children.find(e=>e.attrs['data-sources']==='spec')
  specs.children[0].onclick(); specs.children[1].onclick()
  assert.deepEqual(calls.slice(-2).map(c=>c.source.anchorRef),['SPEC1','SPEC2'])
  role('sva').onclick()
  const sva=row.children.find(e=>e.attrs['data-sources']==='sva')
  sva.children[0].onclick(); sva.children[1].onclick()
  assert.deepEqual(calls.slice(-2).map(c=>c.source.anchorRef),['SVA1','SVA2'])
  role('rtl').onclick()
  const rtl=row.children.find(e=>e.attrs['data-endpoints']==='1')
  rtl.children[0].onclick(); rtl.children[1].onclick()
  assert.deepEqual(calls.slice(-2).map(c=>c.endpoint.artifactId),['RTL1','RTL2'])
  assert.ok(calls.every(c=>c.snapshot==='S1' && c.profile==='P1'))
})

test('IF-AT-07 missing or stale evidence disables navigation', () => {
  const root=doc.createElement('root'), item=fixture()
  item.sources.sva=[]
  renderInterfaceContract(root,{status:'available',items:[item]},context,()=>assert.fail('unexpected navigation'))
  assert.equal(root.children[0].children.find(e=>e.attrs['data-role']==='sva').disabled,true)
  renderInterfaceContract(root,{status:'available',items:[item]},{snapshot:'S2',profile:'P1'},()=>assert.fail())
  for(const button of root.children[0].children.filter(e=>e.tag==='button')) assert.equal(button.disabled,true)
})
