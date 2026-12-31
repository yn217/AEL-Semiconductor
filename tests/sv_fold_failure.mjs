import assert from 'node:assert/strict'
import {setupSvFolding,foldedMappedCounts} from '../viewer/rendering/sv-folding.mjs'

function element(){
  const classes=new Set()
  return {hidden:false,children:[],classList:{contains:k=>classes.has(k),remove:k=>classes.delete(k),
    toggle:(k,on)=>on?classes.add(k):classes.delete(k)},
    setAttribute(){},dispatchEvent(){},append(...items){this.children.push(...items)},querySelectorAll(){return []},
    before(node){this.previous=node}}
}
const pane=element(),button=element()
globalThis.document={createElement:element,getElementById:()=>pane}
const view={art:'rtl',hash:'v1',file:{artifactKind:'rtl',lines:20},first:1,rows:['module']}
let fail=true,requests=0
setupSvFolding({button,getView:()=>view,session:()=>'',jump(){},request:async()=>{
  requests++
  if(fail)throw Error('offline')
  return {ok:true,json:async()=>({items:[]})}
}})
button.onclick()
await new Promise(resolve=>setImmediate(resolve))
const status=pane.previous
assert.equal(status.hidden,false)
assert.match(status.children[0].textContent,/取得できません/)
fail=false
status.children[1].onclick()
await new Promise(resolve=>setImmediate(resolve))
assert.equal(status.hidden,true)
assert.equal(requests,2)
console.log('RTL fold failure and retry: PASS')

assert.deepEqual(foldedMappedCounts([
  {line:10,mapped:true,linked:true},{line:11,mapped:true,linked:false},
  {line:12,mapped:true,linked:true},{line:20,mapped:true,linked:true}
],10,12),{count:2,linked:1})
