/** Real WASM test with an independent timer that can terminate a busy solver. */
import {Worker} from 'node:worker_threads';
import fs from 'node:fs/promises';
const timeoutMs=Number(process.env.MOBILE_TEST_TIMEOUT_MS||60000);
let worker,manifest,serial=0;
async function start() {
 worker=new Worker(new URL('./runtime-test-worker.mjs',import.meta.url));
 manifest=await new Promise((resolve,reject)=>{
  const timer=setTimeout(()=>reject(new Error('Runtime startup timeout')),60000);
  worker.on('message',message=>{if(message.type==='ready'){clearTimeout(timer);resolve(message.manifest)}});
  worker.once('error',reject);
 });
}
async function call(request, budgetMs=timeoutMs) {
 const id=++serial;
 return await new Promise((resolve,reject)=> {
  const cleanup=()=>{clearTimeout(timer);worker.off('message',listener);worker.off('error',failed);worker.off('exit',exited)};
  const listener=message=>{if(message.id===id){cleanup();resolve(message.result)}};
  const failed=error=>{cleanup();reject(error)};
  const exited=code=>{const error=new Error('Runtime worker exited before replying: '+code);error.name='WorkerExitError';failed(error)};
  const timer=setTimeout(()=>{const error=new Error('WASM calculation exceeded '+budgetMs+' ms; worker terminated');error.name='TimeoutError';failed(error)},budgetMs);
  worker.on('message',listener);worker.once('error',failed);worker.once('exit',exited);worker.postMessage({id,request});
 });
}
await start();
const catalog=await call({action:'catalog'});
if(!catalog.ok)throw new Error(JSON.stringify(catalog.error));
let entries=catalog.result.modules.flatMap(module=>module.examples.map(example=>({id:example.id,module:module.id,request:example.request})));
if(process.argv[2]) {
 const filter=new Set(JSON.parse(await fs.readFile(process.argv[2],'utf8')));
 entries=entries.filter(entry=>filter.has(entry.module)||filter.has(entry.id));
}
let failures=0;
for(const entry of entries){
 const startTime=performance.now();let result;
 try {result=await call(entry.request,entry.id==='psd-psfb-finite-coss'?Math.max(timeoutMs,600000):timeoutMs)}
 catch(error){result={ok:false,error:{type:error.name||'RuntimeError',message:error.message}};await worker.terminate();await start()}
 if (result.ok) {
  try {
   if (entry.id==='psd-buck-loop' && result.result.summary.design_id!=='3999e680cbe7f7dc5c19') {
    throw new Error('Legacy T01 design identity changed across JSON transport');
   }
   if (entry.id==='psd-synchronous-buck-synthetic') {
    const summary=result.result.summary;
    const checks=[['duty',summary.duty,5/12],['ripple',summary.metrics.inductor_ripple_pp_a,0.6205673758865249],
      ['Q1 RMS',summary.stress.Q1.current_rms_a,1.9399411491289738],['Q2 RMS',summary.stress.Q2.current_rms_a,2.2953693225529914],
      ['conduction loss',result.result.losses.conduction_loss_w,0.157308935475]];
    for(const [name,value,expected] of checks)if(!Number.isFinite(value)||Math.abs(value-expected)>1e-10)throw new Error(name+' independent reference mismatch: '+value);
   }
  } catch(error) {result={...result,ok:false,error:{type:'RegressionError',message:error.message}}}
 }
 if(!result.ok)failures++;
 console.log(JSON.stringify({id:entry.id,module:entry.module,action:entry.request.action,seconds:(performance.now()-startTime)/1000,ok:result.ok,error:result.error,warnings:result.warnings,files:result.files,summary:result.result?.summary,result_keys:Object.keys(result.result||{})}));
}
console.log(JSON.stringify({type:'test_summary',passed:entries.length-failures,failed:failures,total:entries.length,timeout_ms:timeoutMs,psfb_timeout_ms:Math.max(timeoutMs,600000),network:'fetch disabled; disk assets only',runtime:manifest.pyodide,source_sha256:manifest.source_archive_sha256}));
await worker.terminate();
if(failures)process.exitCode=1;
