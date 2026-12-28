// A source-preserving renderer for headings, pipe tables and inline emphasis.
// Coordinates are Unicode code points, as in the anchor contract.
const escape=text=>String(text).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')

// Unselected rendered lines depend on the source revision and Markdown
// context, but not their line number. Reuse identical generated lines.
export function markdownRenderKey(snapshot,artifact,path,text,fenced,table,commentEnd){
  return JSON.stringify([snapshot,artifact,path,fenced,table,commentEnd,text])
}

// Bound both entries and retained HTML size.
export function createMarkdownRenderCache({maxEntries=4096,maxChars=2*1024*1024}={}){
  const entries=new Map()
  let chars=0
  function remove(key){
    const value=entries.get(key)
    if(!value)return
    chars-=value.html.length
    entries.delete(key)
  }
  return {
    get(key){
      const value=entries.get(key)
      if(value){entries.delete(key);entries.set(key,value)}
      return value
    },
    set(key,value){
      remove(key)
      if(maxEntries<1||value.html.length>maxChars)return
      while(entries.size&&(entries.size>=maxEntries||chars+value.html.length>maxChars))
        remove(entries.keys().next().value)
      entries.set(key,value);chars+=value.html.length
    }
  }
}

export function markdownFenceRows(rows,first,initial=null,truncated=null){
  let state=Array.isArray(initial)?initial:initial?.fence||null
  let comment=!!initial?.comment
  let math=!!initial?.math
  const fenced=new Set()
  fenced.comments=new Map()
  fenced.mathStarts=new Set()
  for(let i=0;i<rows.length;i++){
    const text=rows[i], n=first+i
    if(!state&&!comment&&!math){
      // Ordinary source rows cannot start a fence, comment or math block.
      // Avoid running three regular expressions on each line of a large spec.
      let pos=0
      while(pos<3&&text.charCodeAt(pos)===32)pos++
      const c=text.charCodeAt(pos)
      if(c!==36&&c!==60&&c!==96&&c!==126)continue
    }
    const mathMarker=!truncated?.has(n)&&/^ {0,3}\$\$[ \t]*$/.test(text)
    if(!state&&!comment&&(math||mathMarker)){
      fenced.add(n)
      if(mathMarker){if(!math)fenced.mathStarts.add(n);math=!math}
      continue
    }
    const opening=!state&&!comment&&/^ {0,3}<!--/.exec(text)
    if(comment||opening){
      const close=text.indexOf('-->',opening?opening[0].length:0)
      fenced.comments.set(n,Array.from(text.slice(0,close<0?text.length:close+3)).length)
      // A truncated line may contain the closing delimiter beyond the preview.
      // Do not hide subsequent source until its context is known.
      comment=close<0&&!truncated?.has(n)
      continue
    }
    const match=/^ {0,3}(`{3,}|~{3,})(.*)$/.exec(rows[i])
    if(state){
      fenced.add(first+i)
      if(match&&match[1][0]===state[0]&&match[1].length>=state[1]&&!match[2].trim())state=null
    }else if(match){
      fenced.add(first+i);state=[match[1][0],match[1].length]
    }
  }
  return fenced
}

// Resolve project-relative references without turning paths into browser URLs.
export function projectReference(specPath,target,files){
  if(!specPath||!target||/[\\\\?#:%\u0000-\u001f]/.test(target)||target.startsWith('/'))return null
  const parts=String(specPath).split('/').slice(0,-1)
  for(const part of target.split('/')){
    if(!part||part==='.')continue
    if(part==='..'){if(!parts.length)return null;parts.pop()}
    else parts.push(part)
  }
  const path=parts.join('/')
  const file=files instanceof Map?files.get(path):files.find(f=>f.path===path)
  return file&&/^[A-Z][A-Z0-9_-]*$/.test(file.id)?file:null
}

export function diagramReference(specPath,target,files){
  const file=projectReference(specPath,target,files)
  return file?.artifactKind==='diagram'&&/\.svg$/i.test(target)?file.id:null
}

export function tableCells(text){
  if(!text?.includes('|'))return []
  // Most generated tables contain plain BMP text. Their UTF-16 offsets
  // already equal source columns, so no character or delimiter arrays are
  // needed to recognize code spans and escapes.
  if(!text.includes(String.fromCharCode(96))&&!text.includes('\\')&&!/[\uD800-\uDBFF]/.test(text)){
    const pipes=[]
    for(let at=text.indexOf('|');at>=0;at=text.indexOf('|',at+1)){
      pipes.push(at)
      if(pipes.length>129)return []
    }
    const start=!text.slice(0,pipes[0]).trim()?pipes[0]:-1
    const end=!text.slice(pipes.at(-1)+1).trim()?pipes.at(-1):text.length
    const bounds=[start,...pipes.filter(p=>p>start&&p<end),end]
    return bounds.length>129?[]:bounds.slice(0,-1).map((a,i)=>[a+1,bounds[i+1]])
  }
  const chars=Array.from(text), pipes=[]
  const following=codeRunEnds(chars)
  for(let i=0;i<chars.length;){
    if(chars[i]==='\\'){i+=2;continue}
    if(chars[i]==='`'){
      let end=i+1;while(chars[end]==='`')end++
      i=following.get(i)??end;continue
    }
    if(chars[i]==='|'){
      pipes.push(i)
      if(pipes.length>129)return []
    }
    i++
  }
  if(!pipes.length)return []
  const start=chars.slice(0,pipes[0]).every(c=>/\s/.test(c))?pipes[0]:-1
  const end=chars.slice(pipes.at(-1)+1).every(c=>/\s/.test(c))?pipes.at(-1):chars.length
  const bounds=[start,...pipes.filter(p=>p>start&&p<end),end]
  return bounds.length<1||bounds.length>129?[]:
    bounds.slice(0,-1).map((start,i)=>[start+1,bounds[i+1]])
}

function codeRunEnds(chars){
  const runs=[],following=new Map(),nearest=new Map()
  for(let i=0;i<chars.length;){
    if(chars[i]!=='`'){i++;continue}
    const start=i;while(chars[i]==='`')i++
    runs.push([start,i])
  }
  for(let n=runs.length-1;n>=0;n--){
    const [start,end]=runs[n],length=end-start
    following.set(start,nearest.get(length));nearest.set(length,end)
  }
  return following
}

// Identify tables from their delimiter row, including GFM tables without outer pipes.
export function markdownTableRows(rows,first,fenced=new Set(),previous=new Set(),nextRow='',context=null){
  const result=new Set()
  // Adjacent rows serve as both the current row and the look-ahead. Parse
  // each once, and allocate code-point arrays only for actual table rows.
  const parsed=new Map(), delimiters=new Map()
  const textAt=i=>i<rows.length?rows[i]:nextRow
  function cellsAt(i){
    if(!parsed.has(i))parsed.set(i,tableCells(textAt(i)))
    return parsed.get(i)
  }
  function isDelimiter(i){
    if(!delimiters.has(i)){
      const text=textAt(i)||''
      // Data rows cannot be delimiter rows. The allowed characters are all
      // BMP, so source columns are also UTF-16 offsets for the remaining rows.
      const cells=/^[\s|:-]+$/.test(text)?cellsAt(i):[]
      delimiters.set(i,!!cells.length&&cells.every(([a,b])=>/^\s*:?-{3,}:?\s*$/.test(text.slice(a,b))))
    }
    return delimiters.get(i)
  }
  const firstCells=cellsAt(0)
  const startsDelimiter=context?.previousCells===firstCells.length&&firstCells.length>0&&
    isDelimiter(0)
  let active=context?!!context.table||startsDelimiter:previous.has(first-1)||previous.has(first)
  for(let i=0;i<rows.length;i++){
    const n=first+i, cells=cellsAt(i)
    if(fenced.has(n)||!cells.length){active=false;continue}
    const next=!fenced.has(n+1)?cellsAt(i+1):[]
    if(next.length===cells.length&&isDelimiter(i+1))active=true
    if(active)result.add(n)
  }
  return result
}

export function markdownLine(text,intervals=[],fenced=false,resolveDiagram=null,table=false,resolveArtifact=null,commentEnd=null){
  // Plain prose needs no code-point array or inline parsing. Keep the same
  // source-start span used by the full renderer for selection coordinates.
  if(commentEnd===null&&!intervals.length&&!fenced&&!table&&!/[`*_[|!~\\]/.test(text)&&
    !/^\s*(?:[#>+\-]|\d{1,9}[.)])/.test(text)){
    return {className:'',html:text?'<span data-source-start="0">'+escape(text)+'</span>':''}
  }
  // BMP source already has one UTF-16 unit per source column. Keep the
  // string directly; allocate code points only for supplementary text.
  const chars=/[\uD800-\uDBFF]/.test(text)?Array.from(text):text, length=chars.length
  const sliceChars=(a,b)=>typeof chars==='string'?chars.slice(a,b):chars.slice(a,b).join('')
  // Many trace anchors can overlap the same line. Paint their union once.
  const sorted=intervals.map(([a,b])=>[Math.max(0,a),Math.min(length,b)])
    .filter(([a,b])=>a<b).sort((a,b)=>a[0]-b[0]||a[1]-b[1])
  const marks=[]
  for(const [a,b] of sorted){
    const last=marks.at(-1)
    if(last&&a<=last[1])last[1]=Math.max(last[1],b)
    else marks.push([a,b])
  }
  function firstMark(start){
    let lo=0,hi=marks.length
    while(lo<hi){
      const mid=(lo+hi)>>>1
      if(marks[mid][1]<=start)lo=mid+1
      else hi=mid
    }
    return lo
  }
  // Resolve delimiters once per line. Repeated unmatched '[' must not copy
  // and scan a large suffix for every character.
  let delimiters=null
  function linkAt(i,end){
    if(!delimiters){
      const brackets=new Int32Array(length+1), openings=new Int32Array(length+1), parentheses=new Int32Array(length+1)
      let bracket=length, opening=length, parenthesis=length
      brackets[length]=openings[length]=parentheses[length]=length
      for(let j=length-1;j>=0;j--){
        if(chars[j]===']')bracket=j
        if(chars[j]==='[')opening=j
        if(chars[j]===')')parenthesis=j
        brackets[j]=bracket;openings[j]=opening;parentheses[j]=parenthesis
      }
      delimiters={brackets,openings,parentheses}
    }
    const close=delimiters.brackets[i+1]
    if(close<=i+1||delimiters.openings[i+1]<close||close-i-1>256||close+1>=end||chars[close+1]!=='(')return null
    const finish=delimiters.parentheses[close+2]
    if(finish>=end||finish<=close+2||finish-close-2>1024)return null
    const target=sliceChars(close+2,finish)
    if(/[()\s]/u.test(target))return null
    return {labelEnd:close,linkEnd:finish+1,target}
  }
  function piece(start,end){
    let result='',pos=start
    function segment(a,b,paint){
      if(a>=b)return
      const content=escape(sliceChars(a,b))
      const painted=paint?'<mark>'+content+'</mark>':content
      result+='<span data-source-start="'+a+'">'+painted+'</span>'
    }
    for(let i=firstMark(start);i<marks.length&&marks[i][0]<end;i++){
      const [a,b]=marks[i],lo=Math.max(start,a),hi=Math.min(end,b)
      segment(pos,lo,false);segment(lo,hi,true);pos=hi
    }
    segment(pos,end,false)
    return result
  }
  // A source anchor can point at Markdown syntax itself, such as a link
  // destination or a heading marker. Reveal that syntax only while selected
  // so its exact source highlight remains visible in rendered view.
  function selectedSyntax(start,end){
    const index=firstMark(start)
    return index<marks.length&&marks[index][0]<end
  }
  function syntax(start,end){
    const selected=selectedSyntax(start,end)
    return '<span class="md-syntax'+(selected?' md-syntax-selected':'')+'"'+
      (selected?'':' aria-hidden="true"')+'>'+piece(start,end)+'</span>'
  }
  let inlineCodeRuns=null
  function inline(start,end){
    let result='',plain=start
    const unclosed=new Set(),word=c=>!!c&&/[\p{L}\p{N}_]/u.test(c)
    for(let i=start;i<end;i++){
      if(chars[i]==='\\'){i++;continue}
      if(chars[i]==='['&&chars[i-1]!=='!'&&resolveArtifact){
        const match=linkAt(i,end)
        const id=match&&resolveArtifact(match.target)
        if(id&&/^[A-Z][A-Z0-9_-]*$/.test(id)){
          const {labelEnd,linkEnd}=match
          result+=piece(plain,i)+syntax(i,i+1)+
            '<button type="button" class="md-artifact-link" data-artifact-open="'+id+'">'+
            piece(i+1,labelEnd)+'</button>'+syntax(labelEnd,linkEnd)
          i=linkEnd-1;plain=linkEnd;continue
        }
      }
      if(chars[i]==='`'){
        let openingEnd=i+1;while(chars[openingEnd]==='`')openingEnd++
        inlineCodeRuns??=codeRunEnds(chars)
        const closingEnd=inlineCodeRuns.get(i), width=openingEnd-i
        if(closingEnd!==undefined&&closingEnd<=end){
          const close=closingEnd-width
          result+=piece(plain,i)+syntax(i,openingEnd)+
            '<code>'+piece(openingEnd,close)+'</code>'+syntax(close,closingEnd)
          i=closingEnd-1;plain=closingEnd
        }else i=openingEnd-1
        continue
      }
      const token=chars[i]==='*'&&chars[i+1]==='*'?'**':
        (chars[i]==='*'||chars[i]==='_')&&chars[i+1]&&!/\s/.test(chars[i+1])&&
          (chars[i]!=='_'||!word(chars[i-1]))?chars[i]:null
      if(!token||unclosed.has(token))continue
      let close=i+token.length
      while(close+token.length<=end){
        if(chars[close]==='\\'&&token!=='`'){close+=2;continue}
        // Delimiters are one or two ASCII characters. Avoid allocating a
        // sliced array for every character of a long unmatched span.
        const matches=chars[close]===token[0]&&(token.length===1||chars[close+1]===token[1])
        const single=token==='*'||token==='_'
        if(matches&&(!single||(close>i+1&&!/\s/.test(chars[close-1])&&
          chars[close-1]!==token&&chars[close+1]!==token&&(token!=='_'||!word(chars[close+1])))))break
        close++
      }
      if(close+token.length>end){unclosed.add(token);continue}
      const tag=token==='`'?'code':token==='**'?'strong':'em'
      result+=piece(plain,i)+syntax(i,i+token.length)+
        '<'+tag+'>'+piece(i+token.length,close)+'</'+tag+'>'+syntax(close,close+token.length)
      i=close+token.length-1;plain=i+1
    }
    return result+piece(plain,end)
  }
  function cell(a,b,interactive=true){
    let start=a,end=b
    while(start<end&&/\s/.test(chars[start]))start++
    while(end>start&&/\s/.test(chars[end-1]))end--
    return '<span class="md-cell"'+(interactive&&start<end?' role="button" tabindex="-1" title="矢印でセル移動、Enterで関連範囲を選択" data-cell-start="'+start+
      '" data-cell-end="'+end+'"':'')+'>'+inline(a,b)+'</span>'
  }
  function tableResult(cells){
    const separator=cells.every(([a,b])=>/^\s*:?-{3,}:?\s*$/.test(sliceChars(a,b)))
    // Grid borders replace Markdown pipes and delimiter rows. When a source
    // selection touches either, show that row in its original coordinates.
    let cursor=0,selectedBoundary=false
    for(const [start,end] of cells){
      if(selectedSyntax(cursor,start))selectedBoundary=true
      cursor=end
    }
    if(selectedSyntax(cursor,length))selectedBoundary=true
    if(selectedBoundary||(separator&&marks.length)){
      return {className:'md-table md-source-syntax',columns:cells.length,
        html:'<span class="md-source-syntax-line">'+piece(0,length)+'</span>'}
    }
    return {className:'md-table'+(separator?' md-divider':''),columns:cells.length,
      html:'<span class="md-grid">'+cells.map(([a,b])=>cell(a,b,!separator)).join('')+'</span>'}
  }
  if(commentEnd!==null)return {className:'md-comment',
    html:(selectedSyntax(0,commentEnd)?syntax(0,commentEnd):'')+inline(commentEnd,length)}
  if(fenced||/^ {0,3}(?:```|~~~)/.test(text))return {className:'md-fence',html:piece(0,length)}
  const image=/^ {0,3}!\[([^\]\r\n]*)\]\(([^()\s]+)\)\s*$/.exec(text)
  const diagram=image&&resolveDiagram?.(image[2])
  if(diagram&&/^[A-Z][A-Z0-9_-]*$/.test(diagram))return {
    className:'md-diagram',html:piece(0,length)+' <button type="button" class="md-diagram-open" data-diagram-open="'+
      diagram+'">図を開く · '+escape(image[1]||diagram)+'</button>'+
      '<details class="md-diagram-inline" data-diagram-preview="'+diagram+'"><summary>図のプレビュー</summary>'+
      '<div role="img" aria-label="'+escape(image[1]||diagram)+'" data-diagram-canvas></div></details>'}
  const heading=/^(#{1,6})\s+/.exec(text)
  if(heading){
    const n=heading[0].length
    return {className:'md-heading md-h'+heading[1].length,
      html:syntax(0,n)+'<span>'+inline(n,length)+'</span>'}
  }
  if(table||(/^\s*\|/.test(text)&&/\|\s*$/.test(text))){
    if(table){
      const cells=tableCells(text)
      if(cells.length)return tableResult(cells)
    }
    const cells=tableCells(text)
    if(cells.length)return tableResult(cells)
  }
  const list=/^( {0,12})([-+*]|\d{1,9}[.)])(\s+)/.exec(text)
  if(list){
    const end=list[0].length
    return {className:'md-list md-indent-'+Math.min(4,Math.floor(list[1].length/3)),
      html:'<span class="md-list-marker">'+piece(0,end)+'</span>'+inline(end,length)}
  }
  const quote=/^ {0,3}>\s?/.exec(text)
  if(quote){
    const end=quote[0].length
    return {className:'md-quote',html:syntax(0,end)+inline(end,length)}
  }
  return {className:/^\s*```/.test(text)?'md-fence':'',html:inline(0,length)}
}
