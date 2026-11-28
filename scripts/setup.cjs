// Cross-platform setup: Node deps, Anvil binary check, Python venv and locked packages.
// `npm ci` fails on Windows because @foundry-rs/anvil's postinstall uses the POSIX
// form `TARGET_TOOL=anvil node ...`, which cmd.exe cannot parse. We therefore install
// without lifecycle scripts and run that postinstall ourselves with the env var set by Node.
const {spawnSync}=require('node:child_process');
const fs=require('node:fs');
const path=require('node:path');

const ROOT=path.resolve(__dirname,'..');
const isWin=process.platform==='win32';
const args=new Set(process.argv.slice(2));

function run(cmd,cmdArgs,opts={}) {
  console.log(`> ${cmd} ${cmdArgs.join(' ')}`);
  const o={cwd:ROOT,stdio:'inherit',shell:isWin,...opts};
  // With a shell, pass one quoted command string (Node deprecates args + shell:true).
  const q=s=>/[\s"]/.test(s) ? `"${s.replace(/"/g,'\\"')}"` : s;
  const r=o.shell ? spawnSync([cmd,...cmdArgs].map(q).join(' '),o) : spawnSync(cmd,cmdArgs,o);
  if(r.status!==0) throw new Error(`Command failed (${r.status}): ${cmd} ${cmdArgs.join(' ')}`);
}

function nodeDeps() {
  run('npm',['ci','--ignore-scripts']);
  const anvilDir=path.join(ROOT,'node_modules','@foundry-rs','anvil');
  // Usually a no-op: npm already installed the platform package as an optional dependency.
  run(process.execPath,['postinstall.mjs'],{cwd:anvilDir,shell:false,
    env:{...process.env,TARGET_TOOL:'anvil'}});
  run(process.execPath,[path.join(anvilDir,'bin.mjs'),'--version'],{shell:false});
}

function findBootstrapPython() {
  const candidates=process.env.PYTHON_BOOTSTRAP ? [[process.env.PYTHON_BOOTSTRAP]]
    : isWin ? [['py','-3.13'],['python3.13'],['python']] : [['python3.13'],['python3']];
  for(const c of candidates) {
    const r=spawnSync(c[0],[...c.slice(1),'--version'],{encoding:'utf8'});
    if(r.status===0) { console.log(`Using ${c.join(' ')}: ${(r.stdout||r.stderr).trim()}`); return c; }
  }
  throw new Error('No Python found. Install Python 3.13 or set PYTHON_BOOTSTRAP.');
}

function pythonDeps() {
  const venvPython=isWin ? path.join(ROOT,'.venv','Scripts','python.exe') : path.join(ROOT,'.venv','bin','python');
  if(!fs.existsSync(venvPython)) {
    const py=findBootstrapPython();
    run(py[0],[...py.slice(1),'-m','venv','.venv']);
  }
  const version=spawnSync(venvPython,['-c','import sys;print("%d.%d"%sys.version_info[:2])'],{encoding:'utf8'}).stdout.trim();
  // The team's locked environment is Python 3.13: requirements.lock is the exact environment that
  // produced every result (it already contains the dashboard packages).
  if(version==='3.13') {
    run(venvPython,['-m','pip','install','-r','requirements.lock'],{shell:false});
    return;
  }
  console.warn(`WARNING: venv is Python ${version}, not the locked 3.13; installing the top-level pins instead of the lockfile. Results are not guaranteed to be identical.`);
  run(venvPython,['-m','pip','install','-r','requirements.txt'],{shell:false});
  run(venvPython,['-m','pip','install','-r','requirements-dashboard.txt'],{shell:false});
}

try {
  if(!args.has('--python-only')) nodeDeps();
  if(!args.has('--node-only')) pythonDeps();
  console.log('Setup complete.');
} catch(e) {
  console.error(e.message);
  process.exit(1);
}
