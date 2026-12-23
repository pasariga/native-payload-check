const { test } = require('node:test')
const assert = require('node:assert/strict')
const { fromConfig } = require('./napi-plan.cjs')
const ppc = {triple:'powerpc64le-unknown-linux-gnu',arch:'ppc64',platform:'linux',platformArchABI:'linux-ppc64-gnu'}
const wasi = {triple:'wasm32-wasip1-threads',arch:'wasm32',platform:'wasi',platformArchABI:'wasm32-wasi'}
const config = (...targets)=>({targets,binaryName:'myaddon'})
test('Rust target, not npm cpu token, distinguishes byte order',()=>{
  assert.deepEqual(fromConfig(config(ppc)),{schema:1,checks:[{asset:'linux-ppc64-gnu/myaddon.linux-ppc64-gnu.node',format:'elf',architectures:['ppc64le']}]})
  assert.deepEqual(fromConfig(config({...ppc,triple:'powerpc64-unknown-linux-gnu'})).checks[0].architectures,['ppc64'])
})
test('refuses unmapped, duplicate, all-excluded, and implicitly excluded targets',()=>{
  assert.throws(()=>fromConfig(config(ppc,wasi)),/Unmapped/)
  assert.equal(fromConfig(config(ppc,wasi),true).checks.length,1)
  assert.throws(()=>fromConfig(config(wasi),true),/Empty/)
  assert.throws(()=>fromConfig(config(ppc,ppc)),/duplicate/)
  assert.throws(()=>fromConfig(config({...ppc, platform:'unknown'})),/Unmapped/)
})
