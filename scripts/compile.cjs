const fs = require('node:fs');
const path = require('node:path');
const solc = require('solc');
const sources = {};
function collect(dir) {
  for (const ent of fs.readdirSync(dir, {withFileTypes:true})) {
    const file = path.join(dir,ent.name);
    if(ent.isDirectory()) collect(file);
    else if(file.endsWith('.sol')) sources[file.replaceAll('\\','/')]={content:fs.readFileSync(file,'utf8')};
  }
}
collect('contracts');
const input = {language:'Solidity',sources,settings:{optimizer:{enabled:true,runs:200},viaIR:true,
  evmVersion:'cancun',outputSelection:{'*':{'*':['abi','evm.bytecode.object','evm.deployedBytecode.object']}}}};
const output=JSON.parse(solc.compile(JSON.stringify(input),{import:(name)=>{
  const file=path.join('node_modules',name);
  return fs.existsSync(file)?{contents:fs.readFileSync(file,'utf8')}:{error:`Missing import ${name}`};
}}));
for(const err of output.errors||[]) console.error(err.formattedMessage);
if((output.errors||[]).some(x=>x.severity==='error')) process.exit(1);
fs.mkdirSync('build',{recursive:true});
for(const [file, contracts] of Object.entries(output.contracts)) {
  if(!file.startsWith('contracts/')) continue;
  for(const [name,item] of Object.entries(contracts)) {
    fs.writeFileSync(`build/${name}.json`,JSON.stringify({contractName:name,sourceName:file,
      abi:item.abi,bytecode:'0x'+item.evm.bytecode.object,deployedBytecode:'0x'+item.evm.deployedBytecode.object},null,2));
  }
}
fs.writeFileSync('build/compiler.json',JSON.stringify({version:solc.version(),settings:input.settings},null,2));
fs.mkdirSync('interfaces',{recursive:true});
for(const name of ['IResearchPool','ResearchPool','DynamicAController','ScenarioClock','ScenarioOracle'])
  fs.copyFileSync(`build/${name}.json`,`interfaces/${name}.json`);
console.log('Compiled Solidity and exported shared ABI to interfaces/');
