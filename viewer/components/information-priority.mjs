// Decision-critical information stays visible at every density.
export function informationSection(doc,{level,critical=false,label,content,expanded=false}){
  if(!['L0','L1','L2','L3','L4'].includes(level))throw Error('Unknown information level')
  const fixed=level==='L0'||critical
  const section=doc.createElement(fixed?'section':'details')
  section.dataset.informationLevel=level
  if(fixed){
    section.setAttribute('aria-label',label)
    if(critical){
      section.dataset.critical='true'
      const heading=doc.createElement('strong')
      heading.textContent='! '+label
      section.append(heading)
    }
  }else{
    const summary=doc.createElement('summary')
    summary.textContent=label
    section.append(summary)
    section.open=expanded
  }
  section.append(content)
  return section
}
