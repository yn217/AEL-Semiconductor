import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
function greedy(universe,patterns,mandatory=[]){const left=new Set(universe),selected=[];const add=p=>{selected.push(p.id);for(const x of p.covers)left.delete(x)};for(const id of mandatory){const p=patterns.find(p=>p.id===id);if(!p)throw Error("mandatory");add(p)}while(left.size){let best=null,g=0;for(const p of patterns){if(selected.includes(p.id))continue;if(!Number.isSafeInteger(p.cost)||p.cost<=0)throw Error("cost");const n=new Set(p.covers.filter(x=>left.has(x))).size;if(n&&(best===null||BigInt(n)*BigInt(best.cost)>BigInt(g)*BigInt(p.cost)||(BigInt(n)*BigInt(best.cost)===BigInt(g)*BigInt(p.cost)&&p.id<best.id))){best=p;g=n}}if(!best)break;add(best)}return {selected,remaining:[...left].sort()}}
for(const v of JSON.parse(readFileSync(new URL('./pattern-reduction-vectors.json',import.meta.url),'utf8')).vectors)assert.deepEqual(greedy(v.u,v.p,v.m),v.expected);
console.log('5 reference vectors passed');
const semantic=spawnSync(process.env.PYTHON||'python',
  [fileURLToPath(new URL('./run_pattern_reduction_semantics.py',import.meta.url))],{stdio:'inherit'});
if(semantic.error)throw semantic.error;
if(semantic.status!==0)process.exit(semantic.status??1);
