export function validSignalName(name) {
  return typeof name === 'string' && /^[A-Za-z_][A-Za-z0-9_$]{0,255}$/.test(name)
}

export function reverseCoverageLabel(coverage){
  if(coverage?.status==='COMPLETE_WITHIN_SCOPE')return '選択 module の構文索引内で検索完了 · 仕様全体の探索は未実施'
  return '検索範囲は未完了 · 仕様全体の探索は未実施'+
    (coverage?.reasons?.length?' · '+coverage.reasons.join(', '):'')
}

export function reverseLinkLabel(row){
  switch(row?.linkSearchState){
    case 'REGISTERED_OVERLAPS':return '登録関連の範囲重複あり · 意味一致は未判定'
    case 'NO_REGISTERED_OVERLAP':return '選択 module の構文範囲で登録関連の重複なし · 仕様不存在は未確認'
    case 'PARTIAL_LINKS':return '登録関連の一部を表示 · 検索未完了'
    default:return '関連検索は未完了 · 仕様不存在は未確認'
  }
}

// A bounded, module-local syntax lookup. Registered links are not semantic matches.
export function renderSignalCompare(host, {snapshotId,profileId,session,artifactId,module,symbol,openSource}) {
  let generation = 0
  const element = (tag,text) => {
    const node = document.createElement(tag)
    if (text != null) node.textContent = text
    return node
  }
  async function load(offset=0) {
    const ticket=++generation
    host.textContent='取得中…'
    try {
      const response=await fetch('/api/v1/rtl-semantic-review',{method:'POST',
        headers:{'Content-Type':'application/json','X-SAEL-Session':session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({operation:'signal',snapshotId,profileId,artifactId,module,symbol,offset})})
      if(!response.ok)throw Error(response.status===409?'版が変わりました。再取得してください。':'信号を取得できません。')
      const result=await response.json()
      if(ticket!==generation||!host.isConnected)return
      const data=result.data
      host.replaceChildren(element('strong',module+'.'+symbol+' · RTL代入 '+data.total+' 件'),
        element('p',reverseCoverageLabel(data.searchCoverage)))
      for(const row of data.items) {
        const section=element('section')
        const jump=element('button','RTL L'+row.span.startLine+' · '+row.symbol)
        jump.onclick=()=>openSource?.(artifactId,row.span.startLine)
        section.append(jump)
        section.append(element('p',reverseLinkLabel(row)))
        for(const link of row.links) {
          const detail=element('details')
          detail.append(element('summary',link.requirementId+' · '+link.traceId+' · '+link.reviewState),
            element('p',link.title||'名称未記録'),element('pre',link.statement||'要求本文未記録'))
          for(const anchor of link.anchors||[]){
            const source=element('button','仕様原文 · '+anchor.artifactId+' L'+anchor.span.startLine)
            source.type='button'
            source.onclick=()=>window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{
              artifact:anchor.artifactId,hash:anchor.hash,span:anchor.span,search:true,
              sourceContext:{snapshotId,profileId}}}))
            detail.append(source)
          }
          if(link.anchorsTruncated)detail.append(element('small','仕様原文の一部を省略しています。'))
          if(link.statementTruncated)detail.append(element('small','要求本文の一部を省略しています。'))
          section.append(detail)
        }
        if(row.linksTruncated)section.append(element('small','関連の一部を省略しています。'))
        host.append(section)
      }
      const nav=element('nav')
      const prev=element('button','前へ'), next=element('button','次へ')
      prev.disabled=offset===0;next.disabled=data.next===null
      prev.onclick=()=>load(Math.max(0,offset-50));next.onclick=()=>load(data.next)
      nav.append(prev,next);host.append(nav)
    } catch(error) {if(ticket===generation&&host.isConnected)host.textContent=error.message}
  }
  if(!validSignalName(symbol)||!artifactId||!profileId) {
    host.textContent='信号または対象構成が未解決です。'
    return
  }
  load()
}
