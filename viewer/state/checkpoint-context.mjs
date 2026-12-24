import {itemPosition} from '../services/field-pages.mjs'

// Only an explicit stimulusRef establishes a relationship.
export function stimulusForCheckpoint(pattern,checkpoint){
  if(!checkpoint?.stimulusRef||!Array.isArray(pattern.stimulus))return null
  const index=itemPosition(pattern.stimulus,checkpoint.stimulusRef)
  return index<0?null:pattern.stimulus[index]
}

export function stimulusTiming(stimulus){
  if(!stimulus)return ''
  return [stimulus.event,Number.isInteger(stimulus.repeat)?'繰返し '+stimulus.repeat+' 回':null]
    .filter(Boolean).join(' · ')
}
