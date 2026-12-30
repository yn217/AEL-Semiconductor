import test from 'node:test'
import assert from 'node:assert/strict'
import {buildDecorationWindow} from '../viewer/features/spec-rtl/decoration-window.mjs'

test('decoration windows retain input order and exclude stale or ending ranges',async()=>{
  const range=(id,startLine,endLine,endColumn,version='v')=>({id,version,span:{startLine,endLine,endColumn}})
  const data={version:'v',decorations:[range('wide',1,20,2),range('end',2,5,1),
    range('stale',5,5,2,'old'),range('local',5,5,2)]}
  const index=await buildDecorationWindow(data)
  assert.deepEqual(index.query(5,5).map(r=>r.id),['wide','local'])
  assert.deepEqual(index.query(4,4).map(r=>r.id),['wide','end'])
  const canceled=new AbortController();canceled.abort()
  await assert.rejects(buildDecorationWindow(data,canceled.signal))
})
