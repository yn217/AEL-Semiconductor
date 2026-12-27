import assert from 'node:assert/strict'
import {extractionEvidenceCards} from '../viewer/services/perspective-view.mjs'

assert.deepEqual(extractionEvidenceCards({result:null}),[])
assert.deepEqual(extractionEvidenceCards({result:{sourceEvidence:[null,{quote:'原文',occurrenceId:'O1',
  locatorRef:'L1',revisionId:'R1'},{quote:'断片'}]}}),[
  {quote:'原文',occurrenceId:'O1',locatorRef:'L1',revisionId:'R1'},
  {quote:'断片',occurrenceId:null,locatorRef:null,revisionId:null}
])
