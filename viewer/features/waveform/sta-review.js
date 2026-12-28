// Explicit, local-only STA candidate review. No evidence is published here.
export function setupStaReview(root,snapshot,requirement){
  const el=(tag,text='')=>{const e=document.createElement(tag);e.textContent=text;return e}
  root.innerHTML='<p>完全な STA パスを選び、要求・対象範囲・domain を指定してください。</p>'+
    '<label>空の draft EvidenceRun テンプレート JSON <textarea data-template rows="5" spellcheck="false"></textarea></label>'+
    '<label>JSON ファイルから読込 <input data-template-file type="file" accept=".json,application/json"></label>'+
    '<button data-candidate>候補を確認</button><p data-candidate-status role="status"></p>'+
    '<button data-export hidden>候補 JSON を保存</button> <button data-summary hidden>根拠 JSON を保存</button>'+
    '<pre data-candidate-json></pre>'
  const $=key=>root.querySelector('[data-'+key+']')
  let context=null, artifact=null, selected=new Map(), result=null, revision=0
  function invalidate(){
    revision++;result=null;$('export').hidden=true;$('summary').hidden=true
    $('candidate-json').textContent='';$('candidate-status').textContent=''
  }
  function reset(meta=null,id=null){
    invalidate();context=meta;artifact=id;selected.clear();root.hidden=!meta||meta.format!=='primetime-slack-subset'
    $('candidate').disabled=true
  }
  function add(card,row){
    if(!context||context.format!=='primetime-slack-subset'||!row.complete||!row.fieldLines.slack)return
    const box=el('fieldset'), label=el('label'), check=el('input')
    check.type='checkbox';label.append(check,document.createTextNode(' 候補に含める'))
    const inputs={}, prior=selected.get(row.fieldLines.slack)
    check.checked=!!prior
    box.append(label)
    for(const [key,title,initial] of [['requirementId','要求 ID',requirement()||''],['scope','対象範囲',''],['domain','Domain','']]){
      const field=el('label',title+' '), input=el('input')
      input.value=prior?.[key]??initial;input.maxLength=128;input.disabled=!prior;field.append(input);box.append(field);inputs[key]=input
      input.oninput=()=>{invalidate();update()}
    }
    const line=row.fieldLines.slack
    const update=()=>{
      if(check.checked){
        const binding={slackLine:line}
        for(const key of ['startpoint','endpoint','pathGroup','checkType','launchClock','captureClock'])binding[key]=row[key]
        for(const key of Object.keys(inputs))binding[key]=inputs[key].value.trim()
        selected.set(line,binding)
      }else selected.delete(line)
      $('candidate').disabled=!selected.size
    }
    check.onchange=()=>{invalidate();for(const input of Object.values(inputs))input.disabled=!check.checked;update()}
    card.append(box)
  }
  $('template').oninput=invalidate
  $('template-file').onchange=async()=>{
    const file=$('template-file').files[0];if(!file)return
    if(file.size>1048576){$('candidate-status').textContent='JSON は 1 MiB 以下にしてください。';return}
    $('template').value=await file.text();invalidate()
  }
  $('candidate').onclick=async()=>{
    invalidate();const rev=revision
    try{
      if(!context?.timeUnit||!context?.mode||!context?.corner)throw Error('時間単位、モード、コーナーを指定して再プレビューしてください。')
      if([...selected.values()].some(b=>!b.requirementId||!b.scope||!b.domain))throw Error('選択した全パスに要求・対象範囲・Domain が必要です。')
      const template=JSON.parse($('template').value)
      const {offset,...request}=context
      request.bindings=[...selected.values()]
      $('candidate-status').textContent='候補を検証中…'
      const response=await fetch('/api/v1/sta-slack-candidate',{method:'POST',headers:{'Content-Type':'application/json',
        'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},body:JSON.stringify({snapshotId:snapshot.snapshotId,
        profileId:snapshot.profileId,artifactId:artifact,template,request})})
      if(!response.ok){
        const error=await response.json().catch(()=>({}))
        throw Error('候補を作成できません。 '+(error.message||'テンプレート、対応付け、報告の版を確認してください。'))
      }
      const data=await response.json();if(rev!==revision)return
      result=data;$('candidate-json').textContent=JSON.stringify(data.candidate,null,2)
      $('candidate-status').textContent=data.summary.selected+' パス · 未選択 '+data.summary.unselectedRecords+' 件 · 未保存・未承認'
      $('export').hidden=false;$('summary').hidden=false
    }catch(e){if(rev===revision)$('candidate-status').textContent=e.message}
  }
  function download(value,name){
    const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)+'\n'],{type:'application/json'}))
    const a=el('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)
  }
  $('export').onclick=()=>{if(result)download(result.candidate,'sta-candidate.json')}
  $('summary').onclick=()=>{if(result)download(result.summary,'sta-provenance.json')}
  reset();return {reset,add}
}
