import {anchorPreviewWindow} from './source-window.mjs'

// Source columns use Unicode code points, as in the Core's source spans.
export function previewSegments(text,line,span){
  const chars=Array.from(text)
  if(line<span.startLine||line>span.endLine)return [text,'','']
  const start=line===span.startLine?Math.max(0,span.startColumn-1):0
  const end=line===span.endLine?Math.max(start,span.endColumn-1):chars.length
  return [chars.slice(0,start).join(''),chars.slice(start,end).join(''),chars.slice(end).join('')]
}

export function createCandidateCompare({dialog,results,sources,files,request,session,signal}){
  const make=(tag,text='')=>{const el=document.createElement(tag);el.textContent=text;return el}
  const panel=make('section');panel.className='candidate-compare';panel.hidden=true
  const header=make('header'), title=make('strong','仕様・RTL 原文比較'), close=make('button','比較を閉じる')
  header.append(title,close);panel.append(header)
  const sourcePicker=make('select');sourcePicker.setAttribute('aria-label','比較する仕様範囲')
  for(const source of sources){const option=make('option',source.anchorId+' · L'+source.span.startLine)
    option.value=source.anchorId;sourcePicker.append(option)}
  panel.append(sourcePicker)
  const columns=make('div');columns.className='candidate-compare-columns';panel.append(columns)
  results.before(panel)
  let controller=null, candidate=null
  const stop=()=>{controller?.abort();panel.hidden=true;dialog.classList.remove('comparing')}
  close.onclick=stop
  signal.addEventListener('abort',()=>{stop();panel.remove()},{once:true})
  function show(next){
    candidate=next;controller?.abort();controller=new AbortController()
    panel.hidden=false;dialog.classList.add('comparing');columns.replaceChildren()
    const owner=controller
    function pane(label,artifact,span){
      const section=make('section'), heading=make('strong',label), code=make('pre'), nav=make('nav')
      const file=files.find(f=>f.id===artifact)
      section.append(heading,make('small',file?.path||artifact),code,nav);columns.append(section)
      if(!file?.hash||!span){code.textContent='原文範囲を取得できません。';return}
      async function load(page=0){
        const window=anchorPreviewWindow(span,page), first=window.first
        nav.replaceChildren();nav.hidden=window.count<=1
        for(const [text,index] of [['前へ',window.index-1],['次へ',window.index+1]]){
          const button=make('button',text);button.disabled=index<0||index>=window.count
          button.onclick=()=>load(index);nav.append(button)
        }
        nav.append(make('small','L'+first+' · '+(window.index+1)+' / '+window.count))
        code.textContent='原文を取得中…'
        const ticket=String(first);code.dataset.window=ticket
        try{
          const query=new URLSearchParams({artifact,hash:file.hash,first:String(first)})
          const response=await request('/api/v1/source-preview?'+query,{signal:owner.signal,
            headers:{'X-SAEL-Session':session}})
          if(!response.ok)throw Error('原文の版または取得範囲を確認してください。')
          const data=await response.json()
          if(owner.signal.aborted||code.dataset.window!==ticket)return
          const truncated=new Set(data.truncated), fragment=document.createDocumentFragment()
          data.rows.slice(0,12).forEach((text,i)=>{
            const line=first+i, row=make('span'), parts=previewSegments(text,line,span)
            row.append(document.createTextNode(String(line).padStart(5,' ')+'  '+parts[0]))
            if(parts[1])row.append(make('mark',parts[1]))
            row.append(document.createTextNode(parts[2]+(truncated.has(line)?' …（長行省略）':'')+'\n'))
            fragment.append(row)
          })
          code.replaceChildren(fragment)
          requestAnimationFrame(()=>{
            const mark=code.querySelector('mark')
            if(!mark||owner.signal.aborted)return
            const bounds=code.getBoundingClientRect(), hit=mark.getBoundingClientRect()
            if(hit.left<bounds.left||hit.left>bounds.right-12)code.scrollLeft+=hit.left-bounds.left-12
            if(hit.top<bounds.top||hit.bottom>bounds.bottom)code.scrollTop+=hit.top-bounds.top-12
          })
        }catch(error){if(!owner.signal.aborted&&code.dataset.window===ticket)code.textContent=error.message}
      }
      load()
    }
    const source=sources.find(s=>s.anchorId===sourcePicker.value)||sources[0]
    pane('仕様',source?.artifact,source?.span)
    pane('RTL · 未承認候補',candidate.artifact,candidate.span)
    panel.scrollIntoView({block:'nearest'})
  }
  sourcePicker.onchange=()=>{if(candidate)show(candidate)}
  return {show,close:stop}
}
