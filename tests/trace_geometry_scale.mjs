// Opt-in CPU microbenchmark for source-column conversion. DOM layout is excluded.
import assert from 'node:assert/strict'
import {performance} from 'node:perf_hooks'
import {writeFileSync} from 'node:fs'
import {textSlice} from '../viewer/rendering/trace-edges.mjs'

function previous(text,start,first,last){
  if(start>=last)return null
  let column=start,from=-1,to=-1,offset=0
  for(const ch of text){
    if(column>=first&&column<last){if(from<0)from=offset;to=offset+ch.length}
    offset+=ch.length;column++
    if(column>=last)break
  }
  return from<0?null:{from,to}
}
const lines=['assign signal = '.repeat(240),'信号'.repeat(1900),'😀信号'.repeat(1200)]
for(const line of lines)for(const start of [0,5])for(const [a,b] of [[0,3],[100,105],[3500,3510],[5000,5010]])
  assert.deepEqual(textSlice(line,start,a,b),previous(line,start,a,b))
const rawMs={previous:[],current:[]}
for(let sample=0;sample<5;sample++)for(const [name,fn] of
  (sample%2?[['current',textSlice],['previous',previous]]:[['previous',previous],['current',textSlice]])){
  const start=performance.now()
  for(let i=0;i<2000;i++)fn(lines[i%lines.length],0,3500,3510)
  rawMs[name].push(performance.now()-start)
}
const report={scope:'CPU source column conversion only; DOM layout excluded',node:process.version,
  platform:process.platform,callsPerSample:2000,rawMs}
const output=JSON.stringify(report,null,2)+'\n'
process.stdout.write(output)
if(process.argv[2])writeFileSync(process.argv[2],output)
