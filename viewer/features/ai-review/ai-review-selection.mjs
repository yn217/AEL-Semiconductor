import {createSelectionContext} from '../../state/selection-context.mjs'

// Fence evidence actions against both selection changes and newer actions.
export function createAiReviewSelection(snapshot,openEvidence){
  const context=createSelectionContext({project:snapshot.projectId,profile:snapshot.profileId,
    revisionId:snapshot.snapshotId,snapshotId:snapshot.snapshotId,instance:snapshot.instanceId??null})
  let scope=null,revoked=false
  return {
    select(next){
      if(scope!==next){scope=next;context.select('Requirement',next)}
    },
    revision(){return context.value().revision},
    async open(revision,finding,result){
      // A detached card may still receive an event after A -> B -> A.
      if(revoked||revision!==context.value().revision||!scope)return false
      const ticket=context.begin('evidence',{target:scope,scope,targetKind:'Requirement',
        targetRevision:snapshot.snapshotId??null})
      await Promise.resolve()
      if(!context.finish(ticket,'ok'))return false
      openEvidence(finding,result)
      return true
    },
    revoke(){revoked=true;context.revoke()}
  }
}
