import {exploreTraceGraph,highlightIndirect,tableView} from '../viewer/features/trace-graph/trace-graph.mjs'
const input=JSON.parse(process.argv[2])
const out=[]
for(const c of input){
  const r=exploreTraceGraph(c.graph,c.query)
  const sel=c.selection?[...highlightIndirect(r,c.selection)]:[]
  out.push({id:c.id,result:r,table:tableView(r),highlighted:sel})
}
console.log(JSON.stringify(out))
