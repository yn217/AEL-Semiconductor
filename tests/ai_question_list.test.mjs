import assert from 'node:assert/strict'
import {questionRows,renderQuestionList} from '../viewer/features/ai-review/ai-question-list.mjs'

class El{constructor(t){this.tag=t;this.children=[];this.textContent='';this.attrs={}}
  append(...c){this.children.push(...c)}setAttribute(k,v){this.attrs[k]=v}}
const doc={createElement:t=>new El(t)}
const walk=(e,f)=>{f(e);e.children.forEach(c=>walk(c,f))}
const tags=e=>{const s=new Set();walk(e,x=>s.add(x.tag));return s}
const texts=e=>{const a=[];walk(e,x=>x.textContent&&a.push(x.textContent));return a.join('\n')}

const items=[
  {questionId:'QA-1',version:1,state:'open',requirementId:'REQ-1',question:'満杯時は?',targetRefs:['spec:3']},
  {questionId:'QA-2',version:2,state:'held',requirementId:'REQ-1',question:'空時は?',targetRefs:[]},
  {questionId:'QA-3',version:2,state:'awaiting_reevaluation',requirementId:'REQ-1',question:'リセットは?',targetRefs:[],
    designerAnswer:{author:'yn',text:'非同期'},stale:true},
  {questionId:'QA-4',version:3,state:'reevaluated',requirementId:'REQ-1',question:'幅は?',targetRefs:[],
    designerAnswer:{author:'yn',text:'8bit'},reevaluation:{verdict:'supported',modelId:'m1'}}]
const root=renderQuestionList(doc,items)
const t=tags(root)
for(const bad of ['input','textarea','form','button','select','a'])assert.ok(!t.has(bad),bad)
const out=texts(root)
const versioned=texts(renderQuestionList(doc,[{...items[2],snapshotId:'S1',profileId:'P1',
  designerAnswer:{author:'yn',text:'非同期',version:2},reevaluation:{verdict:'supported',modelId:'m1',answerVersion:2}}]))
for(const s of ['QA-3 · snapshot S1 · profile P1','版 2','回答版 2'])assert.ok(versioned.includes(s),s)
for(const s of ['回答待ち · 版 1','保留 · 版 2','回答後の再評価待ち · 版 2','再評価済み · 版 3','設計者回答（yn）· 非同期',
  '再評価 · 現入力で支持 · 自己申告 m1','入力版またはプロファイルが現在と異なります'])assert.ok(out.includes(s),s)
assert.ok(!/承認済|PASS/.test(out))

const rows=questionRows([{state:'bogus',version:'x'},null])
assert.equal(rows[0].state,'未知の状態')
assert.equal(rows[0].version,null)
assert.equal(rows[1].questionId,'')
assert.equal(questionRows(undefined).length,0)
assert.ok(texts(renderQuestionList(doc,[])).includes('AI質問はありません'))
console.log('AI question list: PASS')
