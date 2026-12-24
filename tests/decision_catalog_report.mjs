import assert from 'node:assert/strict'
import {parseCombinationReport} from '../viewer/features/operation-combination/interaction-preview.mjs'

const report={snapshotId:'snap',profileId:'default',inputDigest:'a'.repeat(64),
  catalogErrors:{},cases:[],duplicateCandidates:[],
  tables:[{id:'DT-FIFO',issues:[],caseCount:'24',approval:'not_reviewed'}]}
const parse=r=>parseCombinationReport(JSON.stringify({data:r}),'snap','default')
assert.deepEqual(parse(report),report)
assert.throws(()=>parse({...report,tables:[{...report.tables[0],approval:'approved'}]}),/無効/)
assert.throws(()=>parse({...report,tables:[{...report.tables[0],issues:['invalid_schema']}]}),/無効/)
assert.throws(()=>parse({...report,tables:[{...report.tables[0],caseCount:'-1'}]}),/無効/)
assert.doesNotThrow(()=>parse({...report,tables:[{id:'DT-BAD',issues:['invalid_schema'],
  caseCount:null,approval:'not_reviewed'}]}))
const page={tableId:'DT-FIFO',candidateOnly:true,status:'preview',constraintsEvaluated:false,
  total:'24',start:'0',next:'1',rows:[{id:'DC-'+'A'.repeat(64),selections:{AX:'LOW'},
    cells:[{outputId:'OUT',specificationState:'needs_review',expectationCandidates:[]}]}]}
assert.doesNotThrow(()=>parse({...report,tablePage:page}))
assert.throws(()=>parse({...report,tablePage:{...page,candidateOnly:false}}),/無効/)
assert.throws(()=>parse({...report,tablePage:{...page,rows:[{...page.rows[0],cells:[{}]}]}}),/無効/)
