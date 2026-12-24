import assert from 'node:assert/strict'
import {normalizeThread,normalizeComment,applyThreadAction,editComment,threadView,renderThreadDrawer,renderCommentMarkdown} from '../viewer/features/gap-review/review-comments.mjs'
const raw={id:'T1',revision:3,baseSnapshotId:'S1',profileId:'P1',targetRefs:['SPEC-1'],anchorRefs:['ANC-1'],status:'open',
  comments:[{id:'C1',actorId:'u',createdAt:'2026-01-01T00:00:00Z',body:'x',revision:1}],historyRefs:[]}
const t=normalizeThread(raw).value
assert.ok(t)
assert.deepEqual(normalizeThread({...raw,status:'done'}).missing,['status'])
assert.equal(normalizeThread({...raw,anchorRefs:undefined}).ok,false)
assert.equal(normalizeComment({id:'c'}).ok,false)
const ctx={expectedRevision:3,actorId:'u',now:'t',id:'C2'}
// COMM-D02: conflict keeps the draft
const c=applyThreadAction(t,{type:'reply',body:'draft'},{...ctx,expectedRevision:2})
assert.equal(c.status,409);assert.equal(c.draft,'draft');assert.equal(c.thread,t)
// COMM-D01/D04: resolve needs a reason, reopen keeps history, no approval field
const r=applyThreadAction(t,{type:'reply',body:'y'},ctx).thread
assert.equal(r.comments.length,2)
assert.equal(applyThreadAction(r,{type:'resolve',reason:' '},{...ctx,expectedRevision:4}).code,'reason_required')
const res=applyThreadAction(r,{type:'resolve',reason:'ok'},{...ctx,expectedRevision:4}).thread
assert.equal(res.status,'resolved');assert.ok(!('approval' in res))
const re=applyThreadAction(res,{type:'reopen'},{...ctx,expectedRevision:5}).thread
assert.equal(re.status,'reopened');assert.equal(re.historyRefs.length,3)
assert.equal(applyThreadAction(t,{type:'reopen'},ctx).code,'bad_transition')
// edit keeps the old body
const e=editComment(t,'C1','new',{expectedRevision:1,now:'t2'}).thread
assert.ok(e.historyRefs[0].includes(':x'));assert.equal(e.comments[0].editedAt,'t2')
assert.equal(editComment(t,'C1','n',{expectedRevision:9,now:'t'}).status,409)
// COMM-D03: stale anchors are not relocated; profile mismatch is flagged
const v=threadView(t,{snapshotId:'S2',profileId:'P2'})
assert.equal(v.stale,true);assert.equal(v.relocated,false);assert.equal(v.profileMismatch,true);assert.deepEqual(v.anchorRefs,['ANC-1'])
assert.equal(threadView(res,{snapshotId:'S2',profileId:'P1'}).passes,false)
// COMM-D05: malicious Markdown is inert
const bad='<script>alert(1)</script> ![x](http://evil/a.png) [l](javascript:alert(1)) <img src=x onerror=1>'
assert.ok(!/<script|<img|<a |<[^>]*(href|src)=/i.test(renderCommentMarkdown(bad)))
const d=renderThreadDrawer({...t,comments:[{...t.comments[0],body:bad}]},{snapshotId:'S1',profileId:'P1'})
assert.ok(!/<script|<img|<a |<[^>]*(href|src)=/i.test(d))
for(const h of ['指摘','根拠','返信','履歴'])assert.ok(d.includes(`<h4>${h}</h4>`))
assert.ok(renderThreadDrawer(t,{snapshotId:'S2',profileId:'P1'}).includes('data-stale="true"'))
console.log('review comment checks passed')
