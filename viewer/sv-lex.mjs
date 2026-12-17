const keywords=new Set(('module endmodule interface endinterface package endpackage import export ' +
  'assign logic wire reg input output inout parameter localparam always always_ff always_comb always_latch ' +
  'if else begin end case endcase default for generate endgenerate function endfunction task endtask ' +
  'assert assume cover property endproperty sequence endsequence posedge negedge disable iff typedef struct enum').split(' '))

// Display-only lexical coloring. Offsets are UTF-16 offsets for DOM slicing.
// This lexer does not resolve symbols or establish source anchors.
export function svLineTokens(text,state={block:false}){
  const tokens=[]
  const lex=/\\[^\s]+|\/\/|\/\*|"|[A-Za-z_$][A-Za-z0-9_$]*|\b[0-9]+(?:'[sS]?[bBoOdDhH][0-9a-fA-F_xXzZ?]+)?/g
  let pos=0
  function add(start,end,kind){if(end>start)tokens.push({start,end,kind})}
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
    if(keywords.has(token))add(start,pos,'keyword')
    else if(/^[0-9]/.test(token))add(start,pos,'number')
    else if(token.startsWith('$'))add(start,pos,'system')
  }
  return tokens
}

export function svWindowTokens(rows){
  const state={block:false}
  return rows.map(row=>svLineTokens(row,state))
}

export function svWindowAnalysis(rows,initial={}){
  const state={block:!!initial.block,string:!!initial.string}, states=[], tokens=[]
  for(const row of rows){
    states.push({block:state.block,string:state.string})
    tokens.push(svLineTokens(row,state))
  }
  return {states,tokens}
}

export function renderSvSlice(text,tokens,start,end,escape){
  let lo=0,hi=tokens.length
  while(lo<hi){const mid=(lo+hi)>>>1;if(tokens[mid].end<=start)lo=mid+1;else hi=mid}
  let cursor=start, html=''
  for(let i=lo;i<tokens.length&&tokens[i].start<end;i++){
    const token=tokens[i], a=Math.max(cursor,token.start), b=Math.min(end,token.end)
    html+=escape(text.slice(cursor,a))+'<span class="sv-'+token.kind+'">'+escape(text.slice(a,b))+'</span>'
    cursor=b
  }
  return html+escape(text.slice(cursor,end))
}
