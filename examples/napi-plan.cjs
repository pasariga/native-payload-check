// Invoke with the addon project as cwd, using its own locked @napi-rs/cli.
const path = require('node:path')
const { createRequire } = require('node:module')
async function plan(cwd, skipWasi) {
  const packageFile = path.resolve(cwd, 'package.json')
  const { readNapiConfig } = createRequire(packageFile)('@napi-rs/cli')
  return fromConfig(await readNapiConfig(packageFile), skipWasi)
}
function fromConfig({ targets, binaryName }, skipWasi = false) {
  const checks = []
  for (const { triple, platform, arch, platformArchABI } of targets) {
    if (platform === 'wasi' && arch === 'wasm32' && skipWasi) {
      console.error('Out of scope (WASI):', triple)
      continue
    }
    const format = {android:'elf', linux:'elf', freebsd:'elf', openharmony:'elf', darwin:'mach-o', win32:'pe'}[platform]
    // Node spells both PowerPC byte orders "ppc64"; use the Rust target.
    const cpu = arch === 'ppc64'
      ? {powerpc64:'ppc64',powerpc64le:'ppc64le'}[triple.split('-')[0]]
      : {x64:'x86_64',ia32:'x86',arm:'arm',arm64:'arm64',riscv64:'riscv64',s390x:'s390x'}[arch]
    if (!format || !cpu) throw Error('Unmapped target: ' + triple)
    checks.push({asset:platformArchABI+'/'+binaryName+'.'+platformArchABI+'.node',format,architectures:[cpu]})
  }
  if (!checks.length || new Set(checks.map(c=>c.asset)).size !== checks.length)
    throw Error('Empty or duplicate native output contract')
  return {schema:1,checks}
}
module.exports = { fromConfig }
if (require.main === module) {
  const args = process.argv.slice(2)
  if (args.length && !(args.length === 1 && args[0] === '--skip-wasi'))
    throw Error('Usage: node napi-plan.cjs [--skip-wasi] (from addon checkout)')
  plan(process.cwd(), args.length === 1).then(p=>console.log(JSON.stringify(p,null,2))).catch(e=>{console.error(e.message);process.exitCode=2})
}
