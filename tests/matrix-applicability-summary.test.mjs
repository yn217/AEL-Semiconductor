import test from 'node:test'
import assert from 'node:assert/strict'
import {matrixQuery} from '../viewer/features/trace-graph/matrix-data.js'

test('applicability summary retains undecided and approved exclusions when filtering', () => {
  const records=[{kind:'Requirement',id:'REQ',verificationScope:'leaf',
    applicability:{profiles:['p']},requiredRelations:['verified_by'],
    acceptance:['A','B','C','D'].map(id=>({id,expected:'expected'}))},
    ...['A','B','C'].map((id,i)=>({kind:'VerificationObligation',id:'OB-'+id,profileId:'p',
      requirementId:'REQ',acceptanceId:id,applicability:['applicable','NA','undecided'][i],naApproved:i===1}))]
  const query=matrixQuery(records,'p')
  const all=query({term:'',start:0,size:10,ticket:1})
  assert.deepEqual([all.summary.n,all.summary.a,all.summary.na,all.summary.undecided,all.summary.missing],[3,1,1,1,1])
  const filtered=query({term:'',flag:'適用未決',start:0,size:10,ticket:2})
  assert.equal(filtered.total,2)
  assert.deepEqual(filtered.summary,all.summary)
  const searched=query({term:'  OB-B  ',flags:'対象外・承認済み|適用未決',match:'any'})
  assert.equal(searched.total,1)
  assert.equal(searched.items[0].ob.id,'OB-B')
  assert.deepEqual(searched.summary,all.summary)
})
