// Search compact requirement catalogs without blocking the page thread.
// Windowed catalogs are ID-sorted, enabling a logarithmic ID-prefix path.
function idPrefix(rows, query, idOrdered) {
  if (!idOrdered || !query.includes('-') || !/^[a-z0-9_-]+$/.test(query)) return null
  let lo = 0, hi = rows.length
  while (lo < hi) {
    const mid = (lo + hi) >>> 1
    if (rows[mid].id.toLowerCase() < query) lo = mid + 1
    else hi = mid
  }
  const matches = []
  for (let i = lo; i < rows.length && rows[i].id.toLowerCase().startsWith(query) && matches.length < 100; i++)
    matches.push({id: rows[i].id, title: rows[i].title})
  return matches.length ? matches : null
}

function matches(row, query) {
  return (row.id + ' ' + row.title).toLowerCase().includes(query)
}

export function createRequirementSearch(rows, idOrdered = false) {
  return term => {
    const query = term.trim().toLowerCase()
    const prefix = idPrefix(rows, query, idOrdered)
    if (prefix) return prefix
    const found = []
    for (const row of rows) {
      if (matches(row, query)) found.push({id: row.id, title: row.title})
      if (found.length === 100) break
    }
    return found
  }
}

export async function searchRequirements(rows, term, idOrdered = false, isCurrent = () => true) {
  const query = term.trim().toLowerCase()
  const prefix = idPrefix(rows, query, idOrdered)
  if (prefix) return prefix
  const found = []
  for (let i = 0; i < rows.length; i++) {
    const row = rows[i]
    if (matches(row, query)) found.push({id: row.id, title: row.title})
    if (found.length === 100) break
    if ((i & 16383) === 16383) {
      await new Promise(resolve => setTimeout(resolve, 0))
      if (!isCurrent()) return null
    }
  }
  return found
}

// Reuse a complete substring match set when the next query extends it.
// Truncated results cannot be used as a candidate set for a narrower query.
export function createRequirementSearcher(rows,idOrdered=false){
  let previousQuery='', previousPositions=null, previousItems=null
  return async (term,isCurrent=()=>true)=>{
    const query=term.trim().toLowerCase()
    if(!isCurrent())return null
    if(previousPositions&&query===previousQuery)return previousItems
    const prefix=idPrefix(rows,query,idOrdered)
    if(prefix){previousPositions=null;previousItems=null;previousQuery='';return prefix}
    const candidates=previousPositions&&query.startsWith(previousQuery)?previousPositions:null
    const found=[], positions=[]
    let complete=true
    for(let i=0;i<(candidates?candidates.length:rows.length);i++){
      if(i&&i%4096===0){
        await new Promise(resolve=>setTimeout(resolve,0))
        if(!isCurrent())return null
      }
      const index=candidates?candidates[i]:i, row=rows[index]
      if(!matches(row,query))continue
      found.push({id:row.id,title:row.title})
      positions.push(index)
      if(found.length===100){complete=false;break}
    }
    if(!isCurrent())return null
    previousQuery=query
    previousPositions=complete&&query?Uint32Array.from(positions):null
    previousItems=previousPositions?found:null
    return found
  }
}
