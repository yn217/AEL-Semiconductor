// A bounded TeX subset rendered with native MathML. Unknown commands are
// reported to the reader; source text remains available for every expression.
const symbols={alpha:'α',beta:'β',gamma:'γ',delta:'δ',epsilon:'ε',theta:'θ',lambda:'λ',
  mu:'μ',pi:'π',rho:'ρ',sigma:'σ',tau:'τ',phi:'φ',omega:'ω',Delta:'Δ',Sigma:'Σ',
  Omega:'Ω',times:'×',cdot:'·',le:'≤',leq:'≤',ge:'≥',geq:'≥',ne:'≠',neq:'≠',
  infty:'∞',rightarrow:'→',land:'∧',lor:'∨',neg:'¬',sum:'∑',pm:'±'}
const esc=s=>s.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')

export function renderMath(source){
  if(typeof source!=='string'||source.length>2048)throw Error('数式が表示上限を超えています。')
  let pos=0
  const space=()=>{while(/\s/.test(source[pos]||'')&&pos<source.length)pos++}
  function group(depth){
    space()
    if(source[pos]==='{'){pos++;return sequence(depth+1,true)}
    return atom(depth+1)
  }
  function atom(depth){
    if(depth>32)throw Error('数式の入れ子が深すぎます。')
    space()
    const ch=source[pos++]
    if(!ch||ch==='}'||ch==='^'||ch==='_')throw Error('数式の構文を確認してください。')
    if(ch==='{')return sequence(depth+1,true)
    if(ch==='\\'){
      const match=/^[A-Za-z]+/.exec(source.slice(pos))
      if(!match)throw Error('未対応の数式コマンドです。')
      const command=match[0];pos+=command.length
      if(command==='frac')return '<mfrac>'+group(depth)+group(depth)+'</mfrac>'
      if(command==='sqrt')return '<msqrt>'+group(depth)+'</msqrt>'
      if(!Object.hasOwn(symbols,command))throw Error('未対応の数式コマンド：\\'+command)
      const value=symbols[command], tag=/[α-ωΑ-Ω]/u.test(value)?'mi':'mo'
      return '<'+tag+'>'+esc(value)+'</'+tag+'>'
    }
    if(/[0-9]/.test(ch)){
      const start=pos-1
      while(/[0-9.]/.test(source[pos]||'')&&pos<source.length)pos++
      return '<mn>'+esc(source.slice(start,pos))+'</mn>'
    }
    const tag=/[\p{L}]/u.test(ch)?'mi':'mo'
    return '<'+tag+'>'+esc(ch)+'</'+tag+'>'
  }
  function sequence(depth,braced=false){
    if(depth>32)throw Error('数式の入れ子が深すぎます。')
    let html=''
    while(true){
      space()
      if(pos===source.length){if(braced)throw Error('閉じ括弧がありません。');break}
      if(source[pos]==='}'){
        if(!braced)throw Error('数式の構文を確認してください。')
        pos++;break
      }
      let base=atom(depth), sub=null, sup=null
      space()
      while(source[pos]==='_'||source[pos]==='^'){
        const op=source[pos++]
        if(op==='_'?sub!==null:sup!==null)throw Error('添字が重複しています。')
        const value=group(depth)
        if(op==='_')sub=value;else sup=value
        space()
      }
      if(sub!==null&&sup!==null)base='<msubsup>'+base+sub+sup+'</msubsup>'
      else if(sub!==null)base='<msub>'+base+sub+'</msub>'
      else if(sup!==null)base='<msup>'+base+sup+'</msup>'
      html+=base
    }
    return '<mrow>'+html+'</mrow>'
  }
  return '<math xmlns="http://www.w3.org/1998/Math/MathML" display="block">'+sequence(0)+'</math>'
}

// Only complete single-line delimiters are offered. Escaped dollars and
// currency-like unmatched delimiters stay in the source.
export function mathExpressions(text){
  const found=[]
  for(const match of text.matchAll(/(?<!\\)(\$\$?)([^$\r\n]{1,2048})\1(?!\$)/g)){
    if(match[2].trim())found.push(match[2])
    if(found.length===8)break
  }
  return found
}

export function extractMathBlock(rows,truncated=[],first=1){
  const marker=/^ {0,3}\$\$[ \t]*$/
  if(truncated.includes(first)||!marker.test(rows[0]||''))throw Error('数式ブロックの開始位置が変わりました。')
  const omitted=new Set(truncated), parts=[]
  let size=0
  for(let i=1;i<Math.min(rows.length,66);i++){
    if(omitted.has(first+i) || (size+=rows[i].length+1)>2048)break
    if(marker.test(rows[i]))return parts.join('\n')
    parts.push(rows[i])
  }
  throw Error('数式ブロックが未終了か、64行・2048文字の表示上限を超えています。')
}

export function openMathPreview(source){
  const previous=document.activeElement, dialog=document.createElement('dialog')
  dialog.className='math-dialog'
  dialog.setAttribute('aria-label','数式プレビュー')
  const heading=document.createElement('h2'), preview=document.createElement('div')
  const original=document.createElement('pre'), close=document.createElement('button')
  heading.textContent='数式プレビュー'
  original.textContent=source
  try{preview.innerHTML=renderMath(source)}
  catch(error){preview.textContent=error.message}
  close.textContent='閉じる';close.onclick=()=>dialog.close()
  dialog.append(heading,preview,original,close)
  dialog.addEventListener('close',()=>{dialog.remove();previous?.focus()},{once:true})
  document.body.append(dialog);dialog.showModal();close.focus()
}
