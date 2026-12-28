import test from 'node:test'
import assert from 'node:assert/strict'
import {setupExternalIntegration} from '../viewer/features/external-integration.mjs'

function fixture() {
  const node = {classList: {add() {}, remove() {}}}
  const doc = {createElement: () => ({remove() {}}), head: {append() {}}}
  const root = {ownerDocument: doc, querySelectorAll: () => [node]}
  const requests = []
  const context = {snapshotId: 'S', profileId: 'P', artifactDigest: 'D'}
  const api = setupExternalIntegration(root, {getContext: () => context,
    resolve: () => new Promise((resolve, reject) => requests.push({resolve, reject}))})
  api.setFollow(true)
  return {api, requests, context}
}

test('a newer selection supersedes an older response', async () => {
  const {api, requests} = fixture()
  const a = api.receive({cause: 'user', correlationToken: 'a'})
  const b = api.receive({cause: 'user', correlationToken: 'b'})
  requests[1].resolve({status: 'resolved', autoReveal: true, candidates: []})
  assert.equal((await b).status, 'resolved')
  requests[0].resolve({status: 'resolved', autoReveal: true, candidates: []})
  assert.equal((await a).status, 'stale')
  api.dispose()
})

test('disconnect and artifact changes invalidate pending responses', async () => {
  const {api, requests, context} = fixture()
  const a = api.receive({cause: 'user', correlationToken: 'a'})
  api.setOnline(false)
  api.setOnline(true)
  requests[0].resolve({status: 'resolved', autoReveal: true, candidates: []})
  assert.equal((await a).status, 'stale')
  const b = api.receive({cause: 'user', correlationToken: 'b'})
  context.artifactDigest = 'new'
  requests[1].resolve({status: 'resolved', autoReveal: true, candidates: []})
  assert.equal((await b).status, 'stale')
  api.dispose()
})

test('obsolete transport failure does not disconnect a newer request', async () => {
  const {api, requests} = fixture()
  const a = api.receive({cause: 'user', correlationToken: 'a'})
  const b = api.receive({cause: 'user', correlationToken: 'b'})
  requests[0].reject(Error('old connection'))
  await a
  assert.equal(api.status().online, true)
  requests[1].resolve({status: 'resolved', autoReveal: false, candidates: []})
  assert.equal((await b).status, 'resolved')
  api.dispose()
})
