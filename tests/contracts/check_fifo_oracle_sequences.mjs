import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
function run(events,mutation="none"){let q=[],w=0,r=0,d=0;const result=[];for(const e of events){const i=e.inputs;let a=0,z=0;if(!i.rst_n){q=[];w=r=d=0;}else{a=Number(i.wr_en===1&&(q.length<8||(mutation==="full_bypass"&&i.rd_en===1)));z=Number(i.rd_en===1&&q.length>0);if(z){d=q.shift();r=(r+1)%8;}if(a){q.push(i.wr_data);w=mutation==="wrap_missing"?w+1:(w+1)%8;}}result.push({sample:{wr_accept:a,rd_accept:z},post:{occupancy:q.length,wr_ptr:w,rd_ptr:r,rd_valid:z,rd_data:d}});}return result;}
const expected=c=>c.events.map(e=>({sample:e.expectedSample,post:e.expectedPost}));
const {cases}=JSON.parse(readFileSync(new URL('./fifo-oracle-sequences.json',import.meta.url),'utf8'));
assert.equal(new Set(cases.map(c=>c.id)).size,cases.length);
for(const c of cases){assert.equal(c.events[0].inputs.rst_n,0);c.events.forEach((e,i)=>assert.equal(e.edge,i));assert.deepEqual(run(c.events),expected(c));}
for(const m of ['full_bypass','wrap_missing'])assert(cases.some(c=>JSON.stringify(run(c.events,m))!==JSON.stringify(expected(c))));
console.log('FIFO reference vectors checked');
