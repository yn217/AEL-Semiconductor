import assert from 'node:assert/strict'
import {judgmentComparisonPreview as preview} from '../tools/ext159_judgment_comparison_preview.mjs'
const base={snapshotId:'s',profileId:'p',requirementId:'R',targetId:'R',inputDigest:'d'}
const a={...base,modelId:'A',verdict:'supported',findings:[]}
const b={...base,modelId:'B',verdict:'contradicted',findings:[]}
assert.equal(preview([a,b])[0].conclusion,'disagree')
assert.equal(preview([a,{...b,verdict:'supported'}])[0].conclusion,'agree')
assert.equal(preview([a,{...b,verdict:'insufficient'}])[0].conclusion,'unknown')
assert.equal(preview([a,{...b,inputDigest:'other'}]).length,2)
assert.equal(preview([a,{...b,modelId:'A'}])[0].conclusion,'unknown')
assert.equal(preview([{modelId:'A'}])[0].conclusion,'unknown')
assert.equal(preview([a,b])[0].approval,'unreviewed')
const finding={artifactId:'rtl',span:{startLine:1,startColumn:1,endLine:1,endColumn:3}}
const evidence=preview([{...a,findings:[finding]},b])[0].evidence
assert.equal(evidence[0].shared,false)
assert.deepEqual(evidence[0].models,['A'])
