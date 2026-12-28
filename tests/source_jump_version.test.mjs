import assert from 'node:assert/strict'
import {sourceJumpMatchesArtifact} from '../viewer/features/spec-rtl/source-window.mjs'

const artifact={id:'rtl',hash:'new'}
assert.equal(sourceJumpMatchesArtifact({hash:'new'},artifact),true)
assert.equal(sourceJumpMatchesArtifact({hash:'old'},artifact),false)
assert.equal(sourceJumpMatchesArtifact({},artifact),true)
assert.equal(sourceJumpMatchesArtifact({},null),false)
