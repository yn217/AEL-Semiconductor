import {markdownLine,tableCells} from '../viewer/rendering/markdown-line.js'

function check(ok,message){if(!ok)throw Error(message)}
function marked(html){
  return [...html.matchAll(/<mark>(.*?)<\/mark>/gs)].map(m=>m[1].replace(/<[^>]+>/g,'')).join('')
}
function sliceChars(text,a,b){return Array.from(text).slice(a,b).join('')}
function selectionOf(text,needle){
  const chars=Array.from(text),target=Array.from(needle)
  for(let i=0;i+target.length<=chars.length;i++){
    if(target.every((c,k)=>chars[i+k]===c))return [i,i+target.length]
  }
  throw Error('needle not found: '+needle)
}

const source=[
  '## 節 😀 見出し',
  '段落 **信号😀** と [RTL参照](../rtl/fifo.sv) と [二つ目](../rtl/fifo.sv) を含む長い日本語の段落です。'.repeat(3),
  '| 項目 | 説明 |',
  '| --- | :---: |',
  '| 信号😀 | `a|b` と 日本語の長いセル内容です |',
]
const crlf=source.join('\r\n').split(/\r?\n/)
check(crlf.length===source.length,'CRLF split count')
check(crlf.every(row=>!row.includes('\r')),'CRLF removed from rows')

const cases=[
  {row:crlf[0],needle:'見出し',table:false},
  {row:crlf[1],needle:'信号😀',table:false},
  {row:crlf[1],needle:'二つ目',table:false},
  {row:crlf[1],needle:'長い日本語の段落',table:false},
]
for(const {row,needle,table} of cases){
  const [a,b]=selectionOf(row,needle)
  const html=markdownLine(row,[[a,b]],false,null,table).html
  check(marked(html)===needle,`selection text mismatch for ${needle}: ${marked(html)}`)
}

{
  const row=crlf[1]
  const [a,b]=selectionOf(row,'信号😀')
  const html=markdownLine(row,[[a,b]]).html
  check(marked(html)===sliceChars(row,a,b),'selection vs source slice')
  check(html.includes('<strong>'),'emphasis kept around selection')
}

{
  const row=crlf[4]
  const cells=tableCells(row)
  const chars=Array.from(row)
  const texts=cells.map(([a,b])=>chars.slice(a,b).join('').trim())
  check(JSON.stringify(texts)===JSON.stringify(['信号😀','`a|b` と 日本語の長いセル内容です']),
    'table cell split: '+JSON.stringify(texts))
  const [a,b]=cells[1]
  const html=markdownLine(row,[[a,b]],false,null,true).html
  check(marked(html).includes('日本語の長いセル内容'),'table cell highlight')
  check(html.includes('data-cell-start'),'table cell coordinates present')
}

{
  const row=crlf[1]
  const first=selectionOf(row,'RTL参照')
  const second=selectionOf(row,'二つ目')
  const html=markdownLine(row,[first,second],false,null,false,()=>'ART-RTL').html
  check(marked(html).includes('RTL参照')&&marked(html).includes('二つ目'),'multiple links highlighted')
  const links=(row.match(/\]\(\.\.\/rtl\/fifo\.sv\)/g)||[]).length
  check((html.match(/data-artifact-open=/g)||[]).length===links,'one button per link')
}

{
  const row=crlf[1]
  const [a,b]=selectionOf(row,'信号😀')
  const shifted=markdownLine(row,[[a+1,b+1]]).html
  check(marked(shifted)!==marked(markdownLine(row,[[a,b]]).html),'shifted selection must not match')
}

{
  const row='a'.repeat(5000)+'😀'
  const [a,b]=[4999,5001]
  const html=markdownLine(row,[[a,b]]).html
  check(marked(html)===sliceChars(row,a,b),'long line selection')
}

{
  const row=crlf[1]
  const html=markdownLine(row,[[row.length+5,row.length+9]]).html
  check(!html.includes('<mark>'),'out-of-range selection must not highlight')
}

{
  const heading='### 仕様'
  const selected=markdownLine(heading,[[1,3]]).html
  check(selected.includes('md-syntax-selected')&&marked(selected)==='##','selected heading syntax is visible')
  check(!markdownLine(heading,[[4,6]]).html.includes('md-syntax-selected'),'ordinary heading text keeps syntax hidden')
  const link='[信号](rtl/fifo.sv)'
  const [a,b]=selectionOf(link,'fifo.sv')
  const target=markdownLine(link,[[a,b]],false,null,false,()=>'ART-RTL').html
  check(target.includes('md-syntax-selected')&&marked(target)==='fifo.sv','selected link destination is visible')
  const comment='<!-- REQ-FIFO-003 -->本文'
  const [c,d]=selectionOf(comment,'REQ-FIFO-003')
  const hidden=markdownLine(comment,[[c,d]],false,null,false,null,comment.indexOf('本文')).html
  check(hidden.includes('md-syntax-selected')&&marked(hidden)==='REQ-FIFO-003','selected comment is visible')
}

{
  const row='| A | B |'
  const pipe=markdownLine(row,[[4,5]],false,null,true).html
  check(marked(pipe)==='|','selected table separator is visible')
  const divider=markdownLine('| --- | --- |',[[2,5]],false,null,true).html
  check(marked(divider)==='---'&&divider.includes('md-source-syntax-line'),
    'selected table divider is visible in source coordinates')
}

console.log('Markdown source range: PASS')
