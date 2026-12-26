// Bounded two-state checks for explicit Boolean expressions. Unsupported syntax remains unknown.
function parseBoolean(text){
  if(typeof text!=='string'||text.length>4096)throw Error('条件式が長すぎます')
  const tokens=[];let offset=0
  const lex=/\s*(1'b[01]|&&|\|\||==|!=|[!()]|[A-Za-z_][A-Za-z0-9_$]*|[01])/y
  while(offset<text.length){
    if(!text.slice(offset).trim())break
    lex.lastIndex=offset;const hit=lex.exec(text)
    if(!hit||tokens.length>=128)throw Error('未対応の条件式')
    tokens.push(hit[1]);offset=lex.lastIndex
  }
  let at=0, depth=0;const names=new Set()
  const take=token=>tokens[at]===token?(at++,true):false
  function atom(){
    if(++depth>24)throw Error('条件式が深すぎます')
    let node
    if(take('!')){const child=atom();node=v=>!child(v)}
    else if(take('(')){node=or();if(!take(')'))throw Error('括弧が不正です')}
    else{
      const name=tokens[at++]
      if(!/^[A-Za-z_][A-Za-z0-9_$]*$/.test(name||''))throw Error('信号名が不正です')
      names.add(name);node=v=>v[name]
      if(tokens[at]==='=='||tokens[at]==='!='){
        const op=tokens[at++], literal=tokens[at++]
        if(!['0','1',"1'b0","1'b1"].includes(literal))throw Error('比較値が未対応です')
        const bit=literal.endsWith('1'), equal=op==='=='
        node=v=>(v[name]===bit)===equal
      }
    }
    depth--;return node
  }
  function and(){let left=atom();while(take('&&')){const a=left,b=atom();left=v=>a(v)&&b(v)}return left}
  function or(){let left=and();while(take('||')){const a=left,b=and();left=v=>a(v)||b(v)}return left}
  const evaluate=or()
  if(at!==tokens.length)throw Error('未対応の条件式')
  return {names,evaluate}
}

export function conditionOverlap(left,right){
  try{
    const a=parseBoolean(left), b=parseBoolean(right), names=[...new Set([...a.names,...b.names])].sort()
    if(names.length>8)return {status:'unknown'}
    for(let i=0;i<2**names.length;i++){
      const values=Object.fromEntries(names.map((name,bit)=>[name,Boolean((i>>bit)&1)]))
      if(a.evaluate(values)&&b.evaluate(values))return {status:'overlap',witness:Object.fromEntries(
        names.map(name=>[name,Number(values[name])]))}
    }
    return {status:'disjoint'}
  }catch{return {status:'unknown'}}
}

export function exceptionDraft(condition,effect,priority){
  const fields=[condition,effect,priority].map(v=>String(v??'').trim())
  if(!fields[0]||!fields[1]||fields.some(v=>/[,\r\n·]/.test(v))||
    fields[2]&&!/^\d{1,6}$/.test(fields[2]))throw Error('例外条件、動作、優先順位を確認してください。')
  return `条件=${fields[0]} · 動作=${fields[1]} · 優先=${fields[2]?String(Number(fields[2])):'未確定'}`
}

export function parseExceptionDraft(text){
  const match=/^条件=([^·]+) · 動作=([^·]+) · 優先=(\d{1,6}|未確定)$/.exec(text.trim())
  return match?{condition:match[1].trim(),effect:match[2].trim(),priority:match[3]==='未確定'?'':match[3]}:null
}
