import {anchorPreviewWindow} from './source-window.mjs'
import {setupAnchorScrollSync} from '../../rendering/anchor-scroll-sync.mjs'

// Source previews are immutable for a content hash. Keep only resolved pages
// for this comparison dialog, so switching candidates reuses the spec pane.
export function createComparisonPreviewCache({maxPages=32,maxBytes=2*1024*1024}={}){
  const entries=new Map()
  let bytes=0
  function remove(key){
    const entry=entries.get(key)
    if(entry){bytes-=entry.bytes;entries.delete(key)}
  }
  return {
    get(key){
      const entry=entries.get(key)
      if(!entry)return undefined
      entries.delete(key);entries.set(key,entry)
      return entry.data
    },
    set(key,data){
      remove(key)
      const size=data.rows.reduce((total,row)=>total+16+row.length*2,0)+data.truncated.length*8
      if(maxPages<1||size>maxBytes)return
      while(entries.size&&(entries.size>=maxPages||bytes+size>maxBytes))remove(entries.keys().next().value)
      entries.set(key,{data,bytes:size});bytes+=size
    }
  }
}

// Source columns use Unicode code points, as in the Core's source spans.
export function previewSegments(text,line,span,column=1){
  const chars=Array.from(text)
  if(line<span.startLine||line>span.endLine)return [text,'','']
  const start=line===span.startLine?Math.max(0,Math.min(chars.length,span.startColumn-column)):0
  const end=line===span.endLine?Math.min(chars.length,Math.max(start,span.endColumn-column)):chars.length
  return [chars.slice(0,start).join(''),chars.slice(start,end).join(''),chars.slice(end).join('')]
}

export function createCandidateCompare({dialog,results,sources,getArtifact,request,session,signal,requirementId}){
  const make=(tag,text='')=>{const el=document.createElement(tag);el.textContent=text;return el}
  const panel=make('section');panel.className='candidate-compare';panel.hidden=true
  const header=make('header'), title=make('strong','仕様・RTL 原文比較'), close=make('button','比較を閉じる')
  const syncButton=make('button','アンカー同期スクロール')
  syncButton.type=close.type='button'
  header.append(title,syncButton,close);panel.append(header)
  const bundleNav=make('nav');bundleNav.hidden=true
  const previous=make('button','前の候補'), position=make('small'), nextButton=make('button','次の候補')
  previous.type=nextButton.type='button'
  bundleNav.append(previous,position,nextButton);panel.append(bundleNav)
  const sourcePicker=make('select');sourcePicker.setAttribute('aria-label','比較する仕様範囲')
  for(const source of sources){const option=make('option',source.anchorId+' · L'+source.span.startLine)
    option.value=source.anchorId;sourcePicker.append(option)}
  panel.append(sourcePicker)
  const columns=make('div');columns.className='candidate-compare-columns';panel.append(columns)
  results.before(panel)
  const previews=createComparisonPreviewCache()
  let controller=null, candidate=null, bundle=null, bundleIndex=0, scrollSync=null
  const stop=()=>{
    controller?.abort();scrollSync?.dispose();scrollSync=null
    panel.hidden=true;dialog.classList.remove('comparing')
  }
  close.onclick=stop
  signal.addEventListener('abort',()=>{stop();panel.remove()},{once:true})
  function show(next, keepBundle=false){
    if(!keepBundle){bundle=null;bundleIndex=0}
    bundleNav.hidden=!bundle
    if(bundle){
      previous.disabled=bundleIndex===0
      nextButton.disabled=bundleIndex===bundle.length-1
      position.textContent='候補 '+(bundleIndex+1)+' / '+bundle.length+' · '+next.symbol+' · L'+next.span.startLine
    }
    const syncEnabled=scrollSync?.enabled||false
    scrollSync?.dispose();scrollSync=null
    candidate=next;controller?.abort();controller=new AbortController()
    panel.hidden=false;dialog.classList.add('comparing');columns.replaceChildren()
    const owner=controller
    function pane(label,artifact,span){
      const section=make('section'), heading=make('strong',label), code=make('pre'), nav=make('nav')
      const file=getArtifact(artifact)
      const longLines=make('div');longLines.className='candidate-long-lines'
      section.append(heading,make('small',file?.path||artifact),code,nav,longLines);columns.append(section)
      if(!file?.hash||!span){code.textContent='原文範囲を取得できません。';return}
      const open=make('button','ワークベンチで原文を開く')
      open.type='button';open.onclick=()=>{
        dialog.close()
        window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{artifact,hash:file.hash,span,
          search:true,relatedIds:requirementId?[requirementId]:[]}}))
      }
      section.insertBefore(open,code)
      async function load(page=0){
        const window=anchorPreviewWindow(span,page), first=window.first
        nav.replaceChildren();nav.hidden=window.count<=1
        for(const [text,index] of [['前へ',window.index-1],['次へ',window.index+1]]){
          const button=make('button',text);button.disabled=index<0||index>=window.count
          button.onclick=()=>load(index);nav.append(button)
        }
        nav.append(make('small','L'+first+' · '+(window.index+1)+' / '+window.count))
        code.textContent='原文を取得中…';longLines.replaceChildren()
        const ticket=String(first);code.dataset.window=ticket
        try{
          const query=new URLSearchParams({artifact,hash:file.hash,first:String(first)})
          const key=query.toString()
          let data=previews.get(key)
          if(!data){
            const response=await request('/api/v1/source-preview?'+query,{signal:owner.signal,
              headers:{'X-SAEL-Session':session}})
            if(!response.ok)throw Error('原文の版または取得範囲を確認してください。')
            data=await response.json()
            if(!owner.signal.aborted)previews.set(key,data)
          }
          if(owner.signal.aborted||code.dataset.window!==ticket)return
          const truncated=new Set(data.truncated.filter(line=>line>=first&&line<first+12)), fragment=document.createDocumentFragment()
          longLines.replaceChildren()
          data.rows.slice(0,12).forEach((text,i)=>{
            const line=first+i, row=make('span'), parts=previewSegments(text,line,span)
            row.dataset.sourceLine=String(line);row.dataset.sourceArtifact=artifact
            row.append(document.createTextNode(String(line).padStart(5,' ')+'  '+parts[0]))
            if(parts[1])row.append(make('mark',parts[1]))
            row.append(document.createTextNode(parts[2]+(truncated.has(line)?' …（長行省略）':'')+'\n'))
            fragment.append(row)
          })
          code.replaceChildren(fragment)
          if(truncated.size){
            const picker=make('select'), open=make('button','長い行の列を表示'), excerpt=make('pre'), controls=make('nav')
            picker.setAttribute('aria-label','省略された行')
            for(const line of truncated){const option=make('option','L'+line);option.value=String(line);picker.append(option)}
            if(truncated.has(span.startLine))picker.value=String(span.startLine)
            longLines.append(picker,open,excerpt,controls)
            let sequence=0
            async function columnsAt(column){
              const line=Number(picker.value), ticket=++sequence
              excerpt.textContent='取得中…';controls.replaceChildren()
              try{
                const query=new URLSearchParams({artifact,hash:file.hash,line:String(line),column:String(column)})
                const response=await request('/api/v1/source-columns?'+query,{signal:owner.signal,headers:{'X-SAEL-Session':session}})
                if(!response.ok)throw Error('指定列を取得できません。')
                const data=await response.json()
                if(owner.signal.aborted||ticket!==sequence)return
                const parts=previewSegments(data.text,line,span,column)
                const mark=make('mark',parts[1])
                excerpt.replaceChildren(document.createTextNode(parts[0]),...(parts[1]?[mark]:[]),document.createTextNode(parts[2]))
                const previous=make('button','前の列'), next=make('button','次の列')
                previous.disabled=column<=1;next.disabled=!data.next
                previous.onclick=()=>columnsAt(Math.max(1,column-4096));next.onclick=()=>columnsAt(data.next)
                controls.append(previous,make('small','L'+line+' · 列 '+column),next)
              }catch(error){if(!owner.signal.aborted&&ticket===sequence)excerpt.textContent=error.message}
            }
            const jump=()=>columnsAt(Math.max(1,(Number(picker.value)===span.startLine?span.startColumn:1)-128))
            open.onclick=jump;picker.onchange=jump
            if(truncated.has(span.startLine))jump()
          }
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
      return code
    }
    const source=sources.find(s=>s.anchorId===sourcePicker.value)||sources[0]
    const left=pane('仕様',source?.artifact,source?.span)
    const right=pane('RTL · 未承認候補',candidate.artifact,candidate.span)
    if(left&&right){
      scrollSync=setupAnchorScrollSync(syncButton,[left,right])
      const anchor=(artifact,span)=>({valid:true,artifact,snapshot:{span}})
      scrollSync.setPair(anchor(source.artifact,source.span),anchor(candidate.artifact,candidate.span))
      if(syncEnabled)scrollSync.setEnabled(true)
    }else{
      syncButton.disabled=true;syncButton.setAttribute('aria-pressed','false')
    }
    panel.scrollIntoView({block:'nearest'})
  }
  function showBundle(candidates,index=0){
    if(!Array.isArray(candidates)||!candidates.length||!Number.isInteger(index)||index<0||index>=candidates.length)return
    bundle=candidates;bundleIndex=index
    show(bundle[bundleIndex],true)
  }
  previous.onclick=()=>{if(bundle&&bundleIndex>0){bundleIndex--;show(bundle[bundleIndex],true)}}
  nextButton.onclick=()=>{if(bundle&&bundleIndex+1<bundle.length){bundleIndex++;show(bundle[bundleIndex],true)}}
  sourcePicker.onchange=()=>{if(candidate)show(candidate,true)}
  return {show,showBundle,close:stop}
}
