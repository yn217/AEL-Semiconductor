// In-memory history for the manual requirement form. Revisions are never submitted automatically.
export function createDraftHistory(initial, limit = 100){
  const copy = value => structuredClone(value)
  let entries = [copy(initial)], position = 0
  return {
    record(value){
      if(JSON.stringify(value) === JSON.stringify(entries[position])) return false
      entries = entries.slice(0, position + 1)
      entries.push(copy(value))
      if(entries.length > limit) entries.shift()
      position = entries.length - 1
      return true
    },
    undo(){ if(position > 0) position--; return copy(entries[position]) },
    redo(){ if(position < entries.length - 1) position++; return copy(entries[position]) },
    get canUndo(){ return position > 0 },
    get canRedo(){ return position < entries.length - 1 },
    get dirty(){ return JSON.stringify(entries[position]) !== JSON.stringify(initial) }
  }
}
