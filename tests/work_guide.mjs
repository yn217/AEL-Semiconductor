import {resumeQuery,guideAction} from '../viewer/work-guide.mjs'
function check(ok,message){if(!ok)throw Error(message)}
const query='project=P&profile=default&req=REQ-FIFO-002&rev=abc&right=pattern&checkpoint=CP-01'
check(resumeQuery(query,'P','default','abc')?.startsWith('#'),'valid resume')
check(!resumeQuery(query,'P','default','old'),'stale revision rejected')
check(!resumeQuery(query,'P','other','abc'),'profile isolation')
check(!resumeQuery(query+'&source=secret','P','default','abc'),'unknown keys rejected')
check(!resumeQuery(query.replace('CP-01','source%20text'),'P','default','abc'),'text rejected')
check(!resumeQuery(query.replace('pattern','https%3A%2F%2Fexample.org'),'P','default','abc'),'invalid mode rejected')
check(guideAction('rtl',false)[0]==='rtl'&&guideAction('rtl',true)[0]==='pattern','RTL stages')
check(guideAction('pattern',true,'VP',null)[0]==='checkpoint','checkpoint required')
check(guideAction('pattern',true,'VP','CP-01')[0]==='sva','SVA after checkpoint')
console.log('Work guide: PASS')
