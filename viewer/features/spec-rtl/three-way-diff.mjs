// Compare lines against the common base. Large inputs retain a single exact
// comparison block instead of allocating an unbounded LCS table.
const lines=text=>text.match(/[^\n]*\n|[^\n]+$/g)||[]
function edits(base,other){
  const n=base.length,m=other.length
  if((n+1)*(m+1)>250000)return n===m&&base.every((v,i)=>v===other[i])?[]:
    [{start:0,end:n,lines:other,coarse:true}]
  const stride=m+1,table=new Uint32Array((n+1)*stride)
  for(let i=n-1;i>=0;i--)for(let j=m-1;j>=0;j--){
    const p=i*stride+j
    table[p]=base[i]===other[j]?1+table[p+stride+1]:Math.max(table[p+stride],table[p+1])
  }
  const result=[]
  let i=0,j=0
  while(i<n||j<m){
    if(i<n&&j<m&&base[i]===other[j]){i++;j++;continue}
    const start=i,replacement=[]
    while(i<n||j<m){
      if(i<n&&j<m&&base[i]===other[j])break
      if(j<m&&(i===n||table[i*stride+j+1]>table[(i+1)*stride+j]))replacement.push(other[j++])
      else i++
    }
    result.push({start,end:i,lines:replacement})
  }
  return result
}

export function threeWayChanges(baseText,currentText,draftText){
  if([baseText,currentText,draftText].some(t=>typeof t!=='string'))return null
  const base=lines(baseText),current=edits(base,lines(currentText)),draft=edits(base,lines(draftText))
  const changes=[...current.map(e=>({...e,side:'current'})),...draft.map(e=>({...e,side:'draft'}))]
    .sort((a,b)=>a.start-b.start||a.end-b.end)
  const groups=[]
  for(const change of changes){
    let group=groups.at(-1)
    const touchesInsertion=group&&change.start===group.end&&
      (change.start===change.end||group.start===group.end)
    if(!group||change.start>=group.end&&!touchesInsertion){
      group={start:change.start,end:change.end,changes:[]};groups.push(group)
    }
    group.end=Math.max(group.end,change.end);group.changes.push(change)
  }
  return groups.map(group=>{
    const original=base.slice(group.start,group.end).join('')
    function apply(side){
      let cursor=group.start,result=''
      for(const e of group.changes.filter(e=>e.side===side)){
        result+=base.slice(cursor,e.start).join('')+e.lines.join('');cursor=e.end
      }
      return result+base.slice(cursor,group.end).join('')
    }
    const current=apply('current'),draft=apply('draft')
    const state=current===draft?'same':current===original?'draft':draft===original?'current':'conflict'
    return {startLine:group.start+1,endLine:Math.max(group.start+1,group.end),
      base:original,current,draft,state,coarse:group.changes.some(e=>e.coarse)}
  })
}
