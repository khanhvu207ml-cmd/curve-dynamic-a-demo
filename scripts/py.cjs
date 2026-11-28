// Run a Python script with the project venv on any OS: `node scripts/py.cjs scripts/run_pilot.py`.
// Override the interpreter with the PYTHON environment variable. Module form works too:
// `node scripts/py.cjs -m streamlit run app/streamlit_app.py`.
const {spawnSync}=require('node:child_process');
const fs=require('node:fs');
const path=require('node:path');

const ROOT=path.resolve(__dirname,'..');
const venv=process.platform==='win32' ? path.join(ROOT,'.venv','Scripts','python.exe')
  : path.join(ROOT,'.venv','bin','python');
const python=process.env.PYTHON || venv;
if(!process.env.PYTHON && !fs.existsSync(python)) {
  console.error(`Missing ${python}. Run \`node scripts/setup.cjs\` first, or set PYTHON.`);
  process.exit(1);
}
const r=spawnSync(python,process.argv.slice(2),{cwd:ROOT,stdio:'inherit',
  env:{...process.env,PYTHONUTF8:'1'}});
process.exit(r.status ?? 1);
