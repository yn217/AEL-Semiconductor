// Bound work and paint width even for generated lines with extreme indentation.
export function codeIndentGuides(text,limit=80){
  let columns=0
  for(let i=0;i<text.length&&columns<limit;i++){
    if(text[i]===' ')columns++
    else if(text[i]==='\t')columns+=4-columns%4
    else break
  }
  return Math.floor(Math.min(columns,limit)/4)*4
}
