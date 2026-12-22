import {normalizeThread,applyThreadAction,threadView,renderThreadDrawer,renderCommentMarkdown} from '../viewer/features/gap-review/review-comments.mjs'
const raw={id:'T1',revision:3,baseSnapshotId:'S1',profileId:'P1',targetRefs:['SPEC-1'],anchorRefs:['ANC-1','ANC-2'],status:'open',
  comments:[{id:'C1',actorId:'u',createdAt:'2026-01-01T00:00:00Z',body:'finding',revision:1}],historyRefs:[]}
const t=normalizeThread(raw).value
const ctx=rev=>({expectedRevision:rev,actorId:'u',now:'t',id:'C'+rev})
const bad='<script>alert(1)</script> ![x](http://evil/a.png) [l](javascript:alert(1)) <img src=x onerror=1> <a href="x">y</a>'
const live=/<script|<img|<a[\s>]|<iframe|<[^>]*\s(on\w+|href|src)=/i
const out={}
const resolved=applyThreadAction(t,{type:'resolve',reason:'fixed'},ctx(3))
out.resolveOk=resolved.ok
out.resolvedStatus=resolved.thread.status
out.resolvedKeys=Object.keys(resolved.thread)
out.resolvedPasses=threadView(resolved.thread,{snapshotId:'S1',profileId:'P1'}).passes
out.resolveNoReason=applyThreadAction(t,{type:'resolve',reason:' '},ctx(3)).ok
out.resolveTwice=applyThreadAction(resolved.thread,{type:'resolve',reason:'again'},ctx(4)).ok
const okReply=applyThreadAction(t,{type:'reply',body:'r'},ctx(3))
out.replyOk=okReply.ok;out.replyRevision=okReply.thread.revision
const c409=applyThreadAction(t,{type:'reply',body:'my draft'},ctx(2))
out.c409={status:c409.status,draft:c409.draft,same:c409.thread===t,comments:c409.thread.comments.length}
const same=threadView(t,{snapshotId:'S1',profileId:'P1'})
const diff=threadView(t,{snapshotId:'S2',profileId:'P1'})
out.sameStale=same.stale
out.diff={stale:diff.stale,relocated:diff.relocated,anchors:diff.anchorRefs,status:diff.status,passes:diff.passes}
out.resolvedOldSnapshotPasses=threadView(resolved.thread,{snapshotId:'S2',profileId:'P1'}).passes
const reopened=applyThreadAction(resolved.thread,{type:'reopen'},ctx(4))
out.reopen={status:reopened.thread.status,history:reopened.thread.historyRefs,comments:reopened.thread.comments.map(c=>c.id)}
out.reopenFromOpen=applyThreadAction(t,{type:'reopen'},ctx(3)).ok
out.benignLive=live.test(renderCommentMarkdown('plain **bold** `code`'))
out.benignHtml=renderCommentMarkdown('plain **bold**')
out.badLive=live.test(renderCommentMarkdown(bad))
out.drawerLive=live.test(renderThreadDrawer({...t,comments:[{...t.comments[0],body:bad}]},{snapshotId:'S1',profileId:'P1'}))
console.log(JSON.stringify(out))
