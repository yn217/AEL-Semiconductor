// Opt-in worker transfer benchmark; includes lexing and message delivery.
import assert from 'node:assert/strict'
import {Worker} from 'node:worker_threads'
import {performance} from 'node:perf_hooks'
import {writeFileSync} from 'node:fs'
import {unpackSvAnalysis,renderSvSlice} from '../viewer/rendering/sv-lex.mjs'

const moduleUrl=new URL('../viewer/rendering/sv-lex.mjs',import.meta.url).href
const worker=new Worker(`
  const {parentPort}=require('node:worker_threads');
  import(${JSON.stringify(moduleUrl)}).then(({svWindowAnalysis,packSvAnalysis})=>{
    parentPort.on('message',({rows,packed})=>{
      const analysis=svWindowAnalysis(rows);
      if(!packed){parentPort.postMessage({analysis});return}
      const wire=packSvAnalysis(analysis);
      parentPort.postMessage({wire},[wire.offsets.buffer,wire.data.buffer]);
    });
  });`,{eval:true})
const rows=Array.from({length:192},()=>('assign logic x = 1; ').repeat(150))
const rawMs={objects:[],transfer:[]}
const request=packed=>new Promise((resolve,reject)=>{
  const done=value=>{worker.off('error',failed);resolve(value)}
  const failed=error=>{worker.off('message',done);reject(error)}
  worker.once('message',done);worker.once('error',failed);worker.postMessage({rows,packed})
})
try{
  const first=await request(false),second=await request(true),decoded=unpackSvAnalysis(second.wire)
  const escape=s=>s
  for(let i=0;i<rows.length;i++)assert.equal(renderSvSlice(rows[i],first.analysis.tokens[i],2700,2750,escape),
    renderSvSlice(rows[i],decoded.tokens[i],2700,2750,escape))
  for(let i=0;i<5;i++)for(const mode of (i%2?['transfer','objects']:['objects','transfer'])){
    const start=performance.now()
    await request(mode==='transfer')
    rawMs[mode].push(performance.now()-start)
  }
  const output=JSON.stringify({scope:'worker lexing and delivery; DOM excluded',node:process.version,
    rows:rows.length,charactersPerRow:rows[0].length,rawMs},null,2)+'\n'
  process.stdout.write(output)
  if(process.argv[2])writeFileSync(process.argv[2],output)
}finally{await worker.terminate()}
