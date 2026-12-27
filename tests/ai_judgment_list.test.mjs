import assert from 'node:assert/strict'
import {judgmentRows,renderJudgmentList} from '../viewer/features/ai-review/ai-judgment-list.mjs'

class El{constructor(t){this.tag=t;this.children=[];this.textContent='';this.attrs={};
  Object.defineProperty(this,'dataset',{value:{},writable:false})}
  append(...c){this.children.push(...c)}setAttribute(k,v){this.attrs[k]=v}}
const doc={createElement:t=>new El(t)}
const walk=(e,f)=>{f(e);e.children.forEach(c=>walk(c,f))}
const tags=e=>{const s=new Set();walk(e,x=>s.add(x.tag));return s}
const texts=e=>{const a=[];walk(e,x=>x.textContent&&a.push(x.textContent));return a.join('\n')}

const normal=[{targetId:'REQ-1',verdict:'supported',summary:'一致',modelId:'m1',
  findings:[{severity:'info',category:'cover',issue:'満杯時の挙動',quote:'full で書込禁止',
    artifactId:'spec',span:{startLine:3,endLine:5}}],limitations:['入力版のみ']}]
const abnormal=[{targetId:'REQ-2',verdict:'weird',findings:[{issue:'x',quote:'q'}]},null]

const t=tags(renderJudgmentList(doc,normal))
for(const bad of ['input','textarea','form','button','select','a','iframe'])assert.ok(!t.has(bad),bad)
const out=texts(renderJudgmentList(doc,normal))
for(const s of ['REQ-1 · 現入力で支持','自己申告 m1','spec L3–5','満杯時の挙動','制約 · 入力版のみ'])assert.ok(out.includes(s),s)
assert.ok(!/承認|PASS/.test(out))

const rows=judgmentRows(abnormal)
assert.equal(rows[0].verdict,'未判定')
assert.equal(rows[0].grounds[0].location,'根拠位置なし（未解決）')
assert.equal(rows[1].targetId,'')
assert.equal(judgmentRows(undefined).length,0)
assert.ok(texts(renderJudgmentList(doc,[])).includes('AI判断はありません'))
const stale=[{...normal[0],freshness:{state:'stale',changed:['rtl','spec'],missing:['pattern'],reason:'dependency changed'},
  reask:{previousJudgmentRef:'d1',reason:'stale',sent:false,approved:false}}]
const staleOut=texts(renderJudgmentList(doc,stale))
let staleMarker=false
walk(renderJudgmentList(doc,stale),e=>{if(e.dataset.freshness==='stale')staleMarker=true})
assert.ok(staleMarker)
for(const s of ['旧版の判断（stale）','変更された入力 rtl, spec','未確認の入力 pattern','再評価候補（未送信・未承認）'])assert.ok(staleOut.includes(s),s)
assert.ok(staleOut.includes('現入力で支持'))
for(const bad of ['input','textarea','form','button','a'])assert.ok(!tags(renderJudgmentList(doc,stale)).has(bad),bad)
const fresh=texts(renderJudgmentList(doc,[{...normal[0],freshness:{state:'fresh',changed:[],missing:[]},reask:null}]))
assert.ok(fresh.includes('現入力と一致')&&!fresh.includes('stale')&&!fresh.includes('再評価候補'))
assert.ok(texts(renderJudgmentList(doc,[{...normal[0],freshness:{state:'bogus'}}])).includes('鮮度不明'))
assert.ok(!texts(renderJudgmentList(doc,normal)).includes('鮮度'))
let selected=null
const located={...normal[0],snapshotId:'s',profileId:'p',
  findings:[{...normal[0].findings[0],span:{startLine:3,startColumn:1,endLine:5,endColumn:4}}]}
const navigable=renderJudgmentList(doc,[located],{onEvidence:(ref,result)=>{selected={ref,result}}})
assert.ok(texts(navigable).includes('snapshot s · profile p · instance 不明 · 入力 digest 不明'))
walk(navigable,e=>{if(e.tag==='button')e.onclick()})
assert.equal(selected.ref.artifactId,'spec')
assert.equal(selected.result.snapshotId,'s')
assert.ok(!tags(renderJudgmentList(doc,[{...located,freshness:{state:'stale'}}],
  {onEvidence:()=>{}})).has('button'))
console.log('AI judgment list: PASS')
