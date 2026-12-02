/** Execute the same runtime as the WebView, using only disk assets. */
import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {createEngine} from '../public/engine.mjs';
const publicDir=fileURLToPath(new URL('../public/',import.meta.url));
// Any accidental dependency download is a test failure, not a cache miss.
globalThis.fetch=async url=>{throw new Error('Offline test rejected fetch: '+url)};
const engine=await createEngine({baseURL:pathToFileURL(publicDir+'/'),indexURL:path.join(publicDir,'runtime/'),persistent:false,
  readAsset:async file=>new Uint8Array(await fs.readFile(path.join(publicDir,file))),
  onProgress:message=>console.log(message)});
const sweep=process.argv.includes('--catalog-sweep');
let entries;
if(sweep) {
  const catalogue=await engine.dispatch({action:'catalog'});
  if(!catalogue.ok)throw new Error(JSON.stringify(catalogue.error));
  entries=catalogue.result.modules.flatMap(module=>module.examples.map(example=>({id:example.id,module:module.id,request:example.request})));
} else {
  const requests=process.argv[2]?JSON.parse(await fs.readFile(process.argv[2],'utf8')):[{action:'catalog'}];
  entries=requests.map((request,i)=>({id:String(i),request}));
}
let failures=0;
for (const entry of entries) {
  const start=performance.now();
  try {
    const result=await engine.dispatch(entry.request);
    const seconds=(performance.now()-start)/1000;
    const evidence=sweep?{id:entry.id,module:entry.module,action:entry.request.action,seconds,ok:result.ok,error:result.error,warnings:result.warnings,files:result.files,result_keys:Object.keys(result.result||{}),summary:result.result?.summary}: {request:entry.request,seconds,...result};
    console.log(JSON.stringify(evidence));
    if (!result.ok) failures++;
  } catch(error) {
    failures++;
    console.log(JSON.stringify({id:entry.id,action:entry.request.action,ok:false,error:String(error.stack||error)}));
  }
}
console.log(JSON.stringify({type:'test_summary',passed:entries.length-failures,failed:failures,total:entries.length,network:'fetch disabled; disk assets only',runtime:engine.manifest.pyodide,source_sha256:engine.manifest.source_archive_sha256}));
if(failures)process.exitCode=1;
