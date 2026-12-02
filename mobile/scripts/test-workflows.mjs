/** Multi-step mobile JSON round trips; candidates may not lose number types. */
import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {createEngine} from '../public/engine.mjs';
const directory=fileURLToPath(new URL('../public/',import.meta.url));
globalThis.fetch=async url=>{throw new Error('Offline test rejected fetch: '+url)};
const engine=await createEngine({baseURL:pathToFileURL(directory+'/'),indexURL:path.join(directory,'runtime/'),persistent:false,
 readAsset:async file=>new Uint8Array(await fs.readFile(path.join(directory,file)))});
const catalog=await engine.dispatch({action:'catalog'});
if(!catalog.ok)throw new Error(JSON.stringify(catalog.error));
const examples=catalog.result.modules.flatMap(module=>module.examples);
let failed=0;
for(const kind of ['llc','ttpl']) {
 try {
  const request=examples.find(example=>example.id===`engineering.guided.candidate.${kind}`).request;
  const candidate=await engine.dispatch(request);
  if(!candidate.ok)throw new Error(JSON.stringify(candidate.error));
  const applied=await engine.dispatch({...request,action:'engineering.guided.apply',candidate:candidate.result.candidate,accept_conditional:true});
  if(!applied.ok||!applied.result.applied)throw new Error(JSON.stringify(applied.error||applied.result));
  const replay=await engine.dispatch(applied.result.next_request);
  if(!replay.ok||replay.result.source_identity!==applied.result.applied_source_identity)throw new Error('Applied controller replay identity failed: '+JSON.stringify(replay.error||replay.result.source_identity));
  const altered=JSON.parse(JSON.stringify(candidate.result.candidate));
  altered.target.crossover_hz*=1.1;
  const rejected=await engine.dispatch({...request,action:'engineering.guided.apply',candidate:altered,accept_conditional:true});
  if(rejected.ok||!/identity|mismatch|target changed/i.test(rejected.error?.message||''))throw new Error('Changed candidate was not rejected by identity validation: '+JSON.stringify(rejected));
  console.log(JSON.stringify({workflow:kind,ok:true,source_identity:replay.result.source_identity,edited_candidate_rejected:true,source_sha256:engine.manifest.source_archive_sha256}));
 }catch(error){failed++;console.log(JSON.stringify({workflow:kind,ok:false,error:String(error.stack||error)}))}
}
console.log(JSON.stringify({type:'test_summary',passed:2-failed,failed,total:2,network:'fetch disabled; disk assets only',source_sha256:engine.manifest.source_archive_sha256}));
if(failed)process.exitCode=1;
