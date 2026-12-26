import assert from 'node:assert/strict'
import {createWorkSessionStorage,workSession,resumeQuery} from '../viewer/components/work-guide.mjs'

function storage(){
  const values=new Map()
  return {getItem:k=>values.get(k)??null,setItem:(k,v)=>values.set(k,v)}
}
const shared=storage(), aTab=storage(), bTab=storage(), key='work:P:F'
const context={project:'P',profile:'F',revision:'S'}
const a=createWorkSessionStorage(shared,aTab,key,context,'a')
const b=createWorkSessionStorage(shared,bTab,key,context,'b')
const query=id=>`#project=P&profile=F&rev=S&req=${id}`
const pane=y=>({verification:{x:0,y}})
a.write(query('REQ-A'),pane(10))
b.write(query('REQ-B'),pane(20))
a.write(query('REQ-A'),pane(30))
assert.equal(a.current().panes.verification.y,30)
assert.equal(b.current().panes.verification.y,20)
assert.equal(a.latest().query,query('REQ-B'))
a.write(query('REQ-C'),pane(40))
assert.equal(b.latest().query,query('REQ-C'))
assert.equal(workSession(JSON.stringify({schemaVersion:9,query:query('REQ-A')}),context),null)
assert.equal(workSession(JSON.stringify({schemaVersion:1,query:query('REQ-A')}),{...context,revision:'OLD'}),null)
assert.equal(resumeQuery(query('REQ-A')+'&req=REQ-B','P','F','S'),null)
assert.equal(workSession(query('REQ-A'),context).query,query('REQ-A'))
console.log('Tab-isolated work sessions OK')
