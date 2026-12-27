import assert from 'node:assert/strict'
import {specFindingBody,SPEC_FINDING_KINDS} from '../viewer/features/gap-review/review-comments.mjs'

assert.equal(specFindingBody({kind:'ambiguity',evidence:'',reason:'条件が曖昧'}),null)
assert.equal(specFindingBody({kind:'unknown',evidence:'原文 p.2',reason:'矛盾'}),null)
assert.equal(specFindingBody({kind:'conflict',evidence:' p.2 と p.4 ',reason:' 優先順位が矛盾 '}),
  '仕様レビュー指摘 [矛盾]\n根拠: p.2 と p.4\n指摘: 優先順位が矛盾')
for(const [kind] of SPEC_FINDING_KINDS)
  assert.ok(specFindingBody({kind,evidence:'原文',reason:'理由'}))
