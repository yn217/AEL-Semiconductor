import assert from 'node:assert/strict'
import {judgmentRows,renderJudgmentList} from '../viewer/features/ai-review/ai-judgment-list.mjs'

class El{constructor(t){this.tag=t;this.children=[];this.textContent='';this.attrs={}}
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
console.log('AI judgment list: PASS')
