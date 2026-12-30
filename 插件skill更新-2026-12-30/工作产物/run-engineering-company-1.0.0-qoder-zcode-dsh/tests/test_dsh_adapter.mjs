import test from 'node:test'
import assert from 'node:assert/strict'
import { apply, name } from '../index.js'

test('registers a provider that exposes the bundled skill', async () => {
  let providerFactory
  const dispose = apply({
    skills: {
      registerProvider(factory) {
        providerFactory = factory
        return () => {}
      },
    },
  })

  assert.equal(typeof dispose, 'function')
  const provider = providerFactory({ signal: new AbortController().signal })
  assert.equal(provider.name, name)

  const candidates = await provider.list({})
  assert.equal(candidates.length, 1)
  const [candidate] = candidates
  assert.equal(candidate.name, 'run-engineering-company')
  assert.equal(candidate.provider, name)
  assert.equal(candidate.source, 'bundled')
  assert.equal(candidate.resourceBase.kind, 'directory')
  assert.ok(
    candidate.resourceBase.path
      .replaceAll('\\', '/')
      .endsWith('/skills/run-engineering-company')
  )

  const skill = await provider.get(candidate, {})
  assert.equal(skill.name, 'run-engineering-company')
  assert.match(skill.content, /^# /)
  assert.deepEqual(skill.invocation, { modelInvocable: true, userInvocable: true })
})
