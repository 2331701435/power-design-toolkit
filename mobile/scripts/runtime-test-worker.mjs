import {parentPort} from 'node:worker_threads';
import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {createEngine} from '../public/engine.mjs';
const directory=fileURLToPath(new URL('../public/',import.meta.url));
globalThis.fetch=async url=>{throw new Error('Offline test rejected fetch: '+url)};
const engine=await createEngine({baseURL:pathToFileURL(directory+'/'),indexURL:path.join(directory,'runtime/'),persistent:false,
 readAsset:async file=>new Uint8Array(await fs.readFile(path.join(directory,file))),
 onProgress:message=>parentPort.postMessage({type:'progress',message})});
parentPort.postMessage({type:'ready',manifest:engine.manifest});
parentPort.on('message',async ({id,request})=> {
 try {parentPort.postMessage({id,result:await engine.dispatch(request)});}
 catch(error){parentPort.postMessage({id,result:{ok:false,error:{type:error.name,message:error.message,stack:error.stack}}});}
});
