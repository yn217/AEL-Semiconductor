import {resumeQuery,guideAction,resumePanes,setupWorkGuide,workModeFor} from '../viewer/components/work-guide.mjs'
function check(ok,message){if(!ok)throw Error(message)}
for(const kind of ['rtl','spec'])check(workModeFor(kind)==='rtl','spec mode')
for(const kind of ['pattern','sva','test'])check(workModeFor(kind)==='pattern','verification mode')
for(const kind of ['evidence','log'])check(workModeFor(kind)==='evidence','results mode')
const query='project=P&profile=default&req=REQ-FIFO-002&rev=abc&right=pattern&checkpoint=CP-01'
check(resumeQuery(query,'P','default','abc')?.startsWith('#'),'valid resume')
check(!resumeQuery(query,'P','default','old'),'stale revision rejected')
check(!resumeQuery(query,'P','other','abc'),'profile isolation')
check(!resumeQuery(query+'&source=secret','P','default','abc'),'unknown keys rejected')
check(!resumeQuery(query.replace('CP-01','source%20text'),'P','default','abc'),'text rejected')
check(!resumeQuery(query.replace('pattern','https%3A%2F%2Fexample.org'),'P','default','abc'),'invalid mode rejected')
check(guideAction('rtl',false)[0]==='rtl'&&guideAction('rtl',true)[0]==='pattern','RTL stages')
check(guideAction('pattern',true,'VP',null)[0]==='checkpoint','checkpoint required')
check(guideAction('pattern',true,'VP','CP-01')[0]==='evidence','evidence after checkpoint')
check(guideAction('evidence',true,'VP','CP-01')[0]==='pattern','return from evidence')
check(resumeQuery(query.replace('right=pattern','right=evidence'),'P','default','abc'),'evidence resume')
check(resumeQuery(query.replace('right=pattern','right=log')+'&layout=stacked','P','default','abc'),
  'log and stacked comparison resume')
check(!resumeQuery(query+'&layout=unknown','P','default','abc'),'invalid layout rejected')
const pane={art:'ART-RTL',hash:'a'.repeat(64),line:123,offset:-7,x:2,y:50}
check(resumePanes({rtl:pane}).rtl.line===123,'source position accepted')
check(!resumePanes({rtl:{...pane,hash:'bad'}}).rtl,'wrong hash rejected')
check(!resumePanes({rtl:{...pane,line:-1}}).rtl,'invalid line rejected')
check(resumePanes({verification:{x:0,y:42}}).verification.y===42,'pattern scroll accepted')
// A restored source position is consumed once, even after subsequent jumps.
const key='sael.last-work:P:default'
globalThis.location={hash:'#'+query}
globalThis.localStorage={getItem:()=>JSON.stringify({query,panes:{rtl:pane}})}
globalThis.sessionStorage={getItem:k=>k===key+'.resume'?JSON.stringify({query:'#'+query,panes:{rtl:pane}}):null,
  removeItem(){}}
const element=()=>({hidden:false,textContent:'',setAttribute(){},after(){},querySelector:()=>element()})
globalThis.document={getElementById:()=>element(),createElement:element}
const guide=setupWorkGuide({project:'P',profile:'default',revision:'abc'},{})
check(!guide.take('rtl','OTHER',pane.hash),'different artifact does not consume position')
check(guide.take('rtl',pane.art,pane.hash)?.line===123,'matching position restored')
check(!guide.take('rtl',pane.art,pane.hash),'subsequent jumps remain authoritative')
console.log('Work guide: PASS')
