// Original page images are rendered on demand from the pinned PDF bytes.
import {request} from '../services/connection.mjs'
let panel=null

export function matchesOcrSource(data,snapshot,page,hash){
  return typeof hash==='string'&&/^[a-f0-9]{64}$/.test(hash)&&data?.snapshotId===snapshot&&
    data.page===page&&data.sourceHash===hash&&data.origin==='local_ocr'&&data.reviewState==='needs_review'
}

export function showOriginalPdf(snapshot,artifact,page,label,total,line=null,sourceHash=null){
  if(!/^[a-f0-9]{64}$/.test(snapshot)||!/^[A-Z][A-Z0-9_-]*$/.test(artifact)||
    !Number.isSafeInteger(page)||!Number.isSafeInteger(total)||page<1||page>total)throw Error('原PDFの位置が無効です。')
  if(panel)panel.close()
  panel=document.createElement('dialog');const owner=panel
  owner.setAttribute('aria-label','原PDF')
  owner.style.cssText='position:fixed;inset:8vh 1vw auto auto;margin:0;width:47vw;height:82vh;max-width:95vw;max-height:95vh;resize:both;overflow:hidden;padding:10px;z-index:20'
  const header=document.createElement('div'), caption=document.createElement('strong')
  const button=text=>{const b=document.createElement('button');b.type='button';b.textContent=text;return b}
  const prev=button('前へ'),next=button('次へ'),close=button('閉じる')
  const smaller=button('−'),larger=button('+'),rotate=button('回転'),scaleLabel=document.createElement('span')
  smaller.setAttribute('aria-label','縮小');larger.setAttribute('aria-label','拡大')
  const scroll=document.createElement('div'), wrapper=document.createElement('div')
  const image=document.createElement('img'), status=document.createElement('p')
  const overlay=document.createElement('div'), matchStatus=document.createElement('small')
  const ocrLanguage=document.createElement('select'),ocrButton=button('OCR候補'),ocrResult=document.createElement('details')
  ocrLanguage.setAttribute('aria-label','OCR言語')
  for(const lang of ['eng','jpn','jpn+eng']){
    const option=document.createElement('option');option.value=lang;option.textContent=lang;ocrLanguage.append(option)
  }
  ocrResult.hidden=true
  ocrResult.style.cssText='max-height:18vh;overflow:auto'
  let ocrRequest=null
  const controller=new AbortController()
  scroll.style.cssText='overflow:auto;height:calc(100% - 42px);background:#ddd'
  wrapper.style.cssText='position:relative;margin:auto'
  image.style.cssText='display:block;position:absolute;left:0;top:0;max-width:none;transform-origin:0 0'
  overlay.style.cssText='position:absolute;left:0;top:0;transform-origin:0 0;pointer-events:none'
  image.alt='登録済み原PDFのページ'
  let current=page, zoom=1, rotation=0, match=null
  const paintMatch=()=>{
    overlay.replaceChildren();matchStatus.textContent=''
    if(current!==page||!match)return
    if(match.status!=='matched'){matchStatus.textContent='原文位置は未確認';return}
    for(const [l,t,r,b] of match.boxes||[]){
      if(![l,t,r,b].every(v=>Number.isFinite(v)&&v>=0&&v<=1)||l>=r||t>=b)continue
      const box=document.createElement('div')
      box.style.cssText='position:absolute;background:rgba(255,190,40,.32);border:1px solid #b87900;box-sizing:border-box'
      box.style.left=l*100+'%';box.style.top=t*100+'%';box.style.width=(r-l)*100+'%';box.style.height=(b-t)*100+'%'
      overlay.append(box)
    }
    matchStatus.textContent=overlay.childElementCount?'原文位置を照合済み':'原文位置は未確認'
  }
  const layout=()=>{
    if(!image.naturalWidth||!image.naturalHeight)return
    const turned=rotation%180!==0, fit=Math.min(1,scroll.clientWidth/(turned?image.naturalHeight:image.naturalWidth))
    const w=image.naturalWidth*fit*zoom,h=image.naturalHeight*fit*zoom
    wrapper.style.width=(turned?h:w)+'px';wrapper.style.height=(turned?w:h)+'px'
    for(const layer of [image,overlay]){layer.style.width=w+'px';layer.style.height=h+'px'}
    const translate=['','translate('+h+'px,0)','translate('+w+'px,'+h+'px)','translate(0,'+w+'px)'][rotation/90]
    for(const layer of [image,overlay])layer.style.transform=translate+' rotate('+rotation+'deg)'
    scaleLabel.textContent=Math.round(zoom*100)+'%'
    smaller.disabled=zoom<=1;larger.disabled=zoom>=3
  }
  const resize=new ResizeObserver(layout);resize.observe(scroll)
  const show=n=>{
    ocrRequest?.abort();ocrRequest=null;ocrButton.disabled=false;ocrResult.hidden=true;ocrResult.replaceChildren()
    current=n;caption.textContent=label+' · p.'+n+' / '+total+' '
    paintMatch()
    prev.disabled=n<=1;next.disabled=n>=total
    status.textContent='原PDFを描画中…';status.hidden=false;image.style.display='none'
    image.src='/api/document-page/'+snapshot+'/'+artifact+'/'+n
  }
  image.onload=()=>{image.style.display='block';status.hidden=true;layout()}
  image.onerror=()=>{image.style.display='none';status.hidden=false;status.textContent='原PDFを描画できません。原PDFを開いて確認してください。'}
  prev.onclick=()=>show(current-1);next.onclick=()=>show(current+1);close.onclick=()=>owner.close()
  smaller.onclick=()=>{zoom=Math.max(1,zoom-.5);layout()}
  larger.onclick=()=>{zoom=Math.min(3,zoom+.5);layout()}
  rotate.onclick=()=>{rotation=(rotation+90)%360;layout()}
  ocrButton.onclick=async()=>{
    ocrRequest?.abort()
    const task=new AbortController();ocrRequest=task
    const requested=current
    ocrButton.disabled=true;ocrResult.hidden=false;ocrResult.open=true
    ocrResult.textContent='ローカルOCRを実行中…'
    try{
      const response=await request('/api/document-ocr/'+snapshot+'/'+artifact+'/'+requested+
        '?language='+encodeURIComponent(ocrLanguage.value),{signal:task.signal})
      if(!response.ok)throw Error('OCRを実行できません。Tesseractと言語データを確認してください。')
      const data=await response.json()
      if(task.signal.aborted||current!==requested)return
      if(!matchesOcrSource(data,snapshot,requested,sourceHash))throw Error('OCR候補の原文版またはページが一致しません。')
      overlay.replaceChildren()
      const summary=document.createElement('summary'),list=document.createElement('div')
      summary.textContent='OCR候補（要レビュー） · '+data.words.length+'語（表示は最大1000語）'
      for(const word of data.words.slice(0,1000)){
        const [l,t,r,b]=word.bbox||[]
        if(![l,t,r,b].every(v=>Number.isFinite(v)&&v>=0&&v<=1)||l>=r||t>=b)continue
        const box=document.createElement('div')
        box.style.cssText='position:absolute;border:1px dashed #b87900;background:rgba(255,190,40,.15);box-sizing:border-box'
        box.style.left=l*100+'%';box.style.top=t*100+'%';box.style.width=(r-l)*100+'%';box.style.height=(b-t)*100+'%'
        overlay.append(box)
        const row=document.createElement('span');row.textContent=word.text+' ('+word.confidence+'%) ';list.append(row)
      }
      matchStatus.textContent='OCR位置候補 · 要レビュー'
      ocrResult.replaceChildren(summary,list)
    }catch(error){if(!task.signal.aborted)ocrResult.textContent=error.message}
    finally{if(ocrRequest===task)ocrButton.disabled=false}
  }
  header.append(caption,prev,next,smaller,scaleLabel,larger,rotate,ocrLanguage,ocrButton,close,matchStatus)
  wrapper.append(image,overlay);scroll.append(status,ocrResult,wrapper);owner.append(header,scroll)
  owner.addEventListener('close',()=>{controller.abort();ocrRequest?.abort();resize.disconnect();owner.remove();if(panel===owner)panel=null},{once:true})
  document.body.append(owner);owner.show();show(page)
  if(Number.isSafeInteger(line)&&line>0){
    matchStatus.textContent='原文位置を照合中…'
    request('/api/document-text-location/'+snapshot+'/'+artifact+'/'+line,{signal:controller.signal})
      .then(r=>r.ok?r.json():null).then(data=>{
        if(!owner.isConnected)return
        match=data?.snapshotId===snapshot&&data.page===page?data:{status:'unknown'}
        if(current===page)paintMatch()
      }).catch(()=>{if(owner.isConnected&&current===page)matchStatus.textContent='原文位置は未確認'})
  }
}
