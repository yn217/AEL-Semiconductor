import assert from 'node:assert/strict'
import {checkRecordDiffPage} from '../viewer/features/spec-rtl/source-diff.js'

const commit='a'.repeat(40)
for(const kind of ['trace','pattern']){
  const data={snapshotId:'s',commit,start:100,[kind+'Id']:'ID',changes:[]}
  const page={snapshotId:'s',data}
  assert.equal(checkRecordDiffPage(page,'s',kind,'ID',commit,100),data)
  for(const invalid of [{...page,snapshotId:'old'},{...page,data:{...data,snapshotId:'old'}},
    {...page,data:{...data,[kind+'Id']:'other'}},{...page,data:{...data,start:0}},
    {...page,data:{...data,commit:'b'.repeat(40)}}])
    assert.throws(()=>checkRecordDiffPage(invalid,'s',kind,'ID',commit,100))
}
