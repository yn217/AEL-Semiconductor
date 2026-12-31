import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'

const source=readFileSync(new URL('../viewer/app/app.js',import.meta.url),'utf8')
const start=source.indexOf("window.addEventListener('sael:source-trace'")
const end=source.indexOf("window.addEventListener('sael:source-jump'",start)
assert.ok(start>=0&&end>start)
let handler,navigation=0,shown=0
const pending=[]
const window={addEventListener:(_,fn)=>{handler=fn}}
const db=new Map([['RTL',{kind:'Artifact',artifactKind:'rtl',hash:'h'}]])
const setup=new Function('env',`with(env){${source.slice(start,end)}}`)
setup({window,db,snapshot:{windowed:true},get navigation(){return navigation},cancelNavigation(){navigation++},
  clearSearchHighlight(){},setMobilePane(){},$:()=>({}),
  load:()=>new Promise(resolve=>pending.push(resolve)),showHitPage:async()=>{shown++}})
const event={detail:{artifact:'RTL',hash:'h',line:1,column:1,endColumn:2}}
const first=handler(event),second=handler(event)
pending[1]();await second
pending[0]();await first
assert.equal(shown,1,'an older trace navigation must not replace the newer one')
