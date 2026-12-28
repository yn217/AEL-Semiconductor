const keywords=new Set(('module endmodule interface endinterface package endpackage import export ' +
  'assign logic wire reg input output inout parameter localparam always always_ff always_comb always_latch ' +
  'if else begin end case endcase default for generate endgenerate function endfunction task endtask ' +
  'assert assume cover property endproperty sequence endsequence posedge negedge disable iff typedef struct enum ' +
  'class endclass extends virtual task endtask rand constraint endgroup covergroup coverpoint cross').split(' '))
const builtinTypes=new Set(('logic wire reg bit byte shortint int longint integer time realtime real shortreal '+
  'string chandle event void signed unsigned').split(' '))

// Display-only lexical coloring. Offsets are UTF-16 offsets for DOM slicing.
// This lexer does not resolve symbols or establish source anchors.
export function svLineTokens(text,state={block:false},maxTokens=Infinity){
  const tokens=[]
  let suppressed=false
  const lex=/\\[^\s]+|`[A-Za-z_$][A-Za-z0-9_$]*|\/\/|\/\*|"|(?:\b[0-9][0-9_]*)?'[sS]?[bBoOdDhH][0-9a-fA-F_xXzZ?]+|'[01xXzZ]|[A-Za-z_$][A-Za-z0-9_$]*|\b[0-9][0-9_]*/g
  let pos=0
  function add(start,end,kind){
    if(end<=start||suppressed)return
    // Dense generated lines cannot be rendered as thousands of DOM spans.
    // Keep scanning for comment/string state even after dropping coloring.
    if(tokens.length>=maxTokens){tokens.length=0;Object.defineProperty(tokens,'dense',{value:true});suppressed=true;return}
    tokens.push({start,end,kind})
  }
  function stringEnd(start){
    let end=start
    state.string=false
    while(end<text.length){
      if(text[end]==='\\'){
        if(end+1===text.length){state.string=true;return text.length}
        end+=2;continue
      }
      if(text[end++]==='"')break
    }
    return end
  }
  if(state.string){const end=stringEnd(0);add(0,end,'string');pos=end}
  while(pos<text.length){
    if(state.block){
      const close=text.indexOf('*/',pos), end=close<0?text.length:close+2
      add(pos,end,'comment');pos=end;state.block=close<0;continue
    }
    lex.lastIndex=pos
    const match=lex.exec(text)
    if(!match)break
    const start=match.index, token=match[0]
    pos=lex.lastIndex
    if(token==='//'){add(start,text.length,'comment');break}
    if(token==='/*'){
      const close=text.indexOf('*/',pos), end=close<0?text.length:close+2
      add(start,end,'comment');pos=end;state.block=close<0;continue
    }
    if(token==='"'){
      const end=stringEnd(pos)
      add(start,end,'string');pos=end;continue
    }
    if(token.startsWith('`'))add(start,pos,'macro')
    else if(builtinTypes.has(token))add(start,pos,'type')
    else if(keywords.has(token))add(start,pos,'keyword')
    else if(/^[0-9']/.test(token))add(start,pos,'number')
    else if(token.startsWith('$'))add(start,pos,'system')
  }
  return tokens
}

export function svWindowTokens(rows){
  const state={block:false}
  return rows.map(row=>svLineTokens(row,state))
}

export function svWindowAnalysis(rows,initial={}){
  const state={block:!!initial.block,string:!!initial.string}, states=[], tokens=[], denseRows=[]
  // Generated RTL commonly repeats lines. Cache only within this analysis
  // and include the incoming lexical state, so comments remain correct.
  const repeated=new Map()
  let retainedChars=0
  for(const row of rows){
    states.push({block:state.block,string:state.string})
    const key=Number(state.block)*2+Number(state.string)
    const variants=repeated.get(row), cached=variants?.get(key)
    if(cached){
      tokens.push(cached.tokens)
      denseRows.push(!!cached.dense)
      state.block=cached.block;state.string=cached.string
      continue
    }
    const result=svLineTokens(row,state,256)
    tokens.push(result)
    denseRows.push(!!result.dense)
    if(row.length<=4096&&result.length<=256){
      while(!variants&&(repeated.size>=2048||retainedChars+row.length>1048576)){
        // Bound retained text even when a caller supplies a very large window.
        const oldest=repeated.keys().next().value
        if(oldest===undefined)break
        repeated.delete(oldest);retainedChars-=oldest.length
      }
      let entry=variants
      if(!entry){entry=new Map();repeated.set(row,entry);retainedChars+=row.length}
      entry.set(key,{tokens:result,dense:!!result.dense,block:state.block,string:state.string})
    }
  }
  return {states,tokens,denseRows,finalState:{...state}}
}

export const tokenKinds=['keyword','number','system','comment','string','type','macro']

// Transfer one buffer per column group instead of cloning an object per token.
export function packSvAnalysis({states,tokens,denseRows,finalState}){
  const offsets=new Uint32Array(tokens.length+1)
  let count=0
  for(let i=0;i<tokens.length;i++){offsets[i]=count;count+=tokens[i].length}
  offsets[tokens.length]=count
  const data=new Uint32Array(count*3)
  let at=0
  const encoded=new WeakMap()
  for(const row of tokens){
    const prior=encoded.get(row)
    if(prior!==undefined){
      const length=row.length*3
      data.copyWithin(at,prior,prior+length);at+=length
      continue
    }
    encoded.set(row,at)
    for(const token of row){
      data[at++]=token.start;data[at++]=token.end;data[at++]=tokenKinds.indexOf(token.kind)
    }
  }
  return {states,offsets,data,denseRows,finalState}
}

export function unpackSvAnalysis({states,offsets,data,denseRows,finalState}){
  const tokens=[]
  for(let i=0;i+1<offsets.length;i++)tokens.push(data.subarray(offsets[i]*3,offsets[i+1]*3))
  return {states,tokens,denseRows,finalState}
}

// Reuse the token cursor when a source row is split into ordered trace spans.
// Random or overlapping slices still seek independently.
export function createSvSliceRenderer(text,tokens,escape){
  const packed=ArrayBuffer.isView(tokens), count=packed?tokens.length/3:tokens.length
  const tokenEnd=i=>packed?tokens[i*3+1]:tokens[i].end
  let next=0, previousEnd=Infinity
  return (start,end)=>{
    if(start<previousEnd){
      let lo=0,hi=count
      while(lo<hi){const mid=(lo+hi)>>>1;if(tokenEnd(mid)<=start)lo=mid+1;else hi=mid}
      next=lo
    }
    while(next<count&&tokenEnd(next)<=start)next++
    let cursor=start,html=''
    for(let i=next;i<count;i++){
      const token=packed?null:tokens[i], begin=packed?tokens[i*3]:token.start
      if(begin>=end)break
      const kind=packed?tokenKinds[tokens[i*3+2]]:token.kind
      const a=Math.max(cursor,begin), b=Math.min(end,tokenEnd(i))
      html+=escape(text.slice(cursor,a))+'<span class="sv-'+kind+'">'+escape(text.slice(a,b))+'</span>'
      cursor=b
      if(tokenEnd(i)<=end)next=i+1
    }
    previousEnd=end
    return html+escape(text.slice(cursor,end))
  }
}

export function renderSvSlice(text,tokens,start,end,escape){
  return createSvSliceRenderer(text,tokens,escape)(start,end)
}
