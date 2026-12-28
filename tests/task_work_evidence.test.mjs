import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import {TASKS,taskSelection} from '../viewer/features/workflow/task-work-evidence.mjs'

test('GUI work areas use existing viewer controls',async()=>{
  const app=await readFile(new URL('../viewer/app/app.js',import.meta.url),'utf8')
  const html=await readFile(new URL('../viewer/app/index.html',import.meta.url),'utf8')
  assert.deepEqual(TASKS.map(t=>t[0]),Array.from({length:10},(_,i)=>'GUI-'+String(i+9).padStart(3,'0')))
  for(const [, , actions] of TASKS)for(const [,tool] of actions){
    if(['rtl','source','pattern'].includes(tool))continue
    assert.ok(app.includes(`'${tool}'`)||html.includes(`id="${tool}"`),tool)
  }
})

test('selection only resolves a pattern in the current requirement context',()=>{
  const context={snapshotId:'S',profileId:'P',requirementId:'R',patterns:[{id:'VP-1'}]}
  assert.equal(taskSelection(null,'VP-1'),null)
  assert.equal(taskSelection({...context,profileId:null},'VP-1'),null)
  assert.equal(taskSelection(context,'VP-2').pattern,null)
  assert.equal(taskSelection(context,'VP-1').pattern.id,'VP-1')
})
