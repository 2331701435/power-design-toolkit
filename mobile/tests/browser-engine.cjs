/* Browser qualification against the actual bundled worker; external networking is denied. */
const {chromium}=require('playwright');
const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
const origin=process.env.MOBILE_TEST_ORIGIN || 'http://127.0.0.1:8765';
const http=require('node:http');
const crypto=require('node:crypto');
const mobileRoot=path.resolve(__dirname,'..');
const evidence=process.env.MOBILE_EVIDENCE || path.resolve(__dirname,'../../../mobile-evidence');
(async()=>{
 fs.mkdirSync(evidence,{recursive:true});
 const testedArtifact=JSON.parse(fs.readFileSync(path.join(mobileRoot,'public/runtime-manifest.json'),'utf8')).source_archive_sha256;
 const server=http.createServer((req,res)=>{
  const target=path.resolve(mobileRoot,'.'+decodeURIComponent(new URL(req.url,origin).pathname));
  if(!target.startsWith(mobileRoot+path.sep)){res.writeHead(403);return res.end();}
  fs.readFile(target,(err,body)=>{if(err){res.writeHead(404);return res.end();}
   const types={'.js':'text/javascript','.mjs':'text/javascript','.wasm':'application/wasm','.json':'application/json','.html':'text/html','.css':'text/css'};
   res.setHeader('Content-Type',types[path.extname(target)]||'application/octet-stream');res.end(body);});
 });
 await new Promise((resolve,reject)=>{server.on('error',reject);server.listen(new URL(origin).port,'127.0.0.1',resolve)});
 console.log('Local test server ready');
 const browser=await chromium.launch({headless:true,executablePath:process.env.MOBILE_BROWSER_BIN,args:['--no-sandbox']});
 console.log('Browser launched');
 const context=await browser.newContext({viewport:{width:390,height:844},deviceScaleFactor:1});
 const external=[],requests=[],receipts=[];
 await context.route('**/*',async route=>{
   const url=new URL(route.request().url());
   if(url.origin!==origin){external.push(url.href);return route.abort();}
   if(url.pathname==='/engine-test.html') return route.fulfill({contentType:'text/html',body:'<!doctype html><title>Bundled mobile worker test</title><body>Offline kernel qualification</body>'});
   requests.push(url.pathname);return route.continue();
 });
 const page=await context.newPage();
 page.on('console',m=>{if(m.type()==='error')console.error(m.text().slice(0,400));});
 async function start(){
   await page.goto(origin+'/engine-test.html');
   await page.evaluate(()=>{
     window.testWorker=new Worker('/public/worker.js',{type:'module'});
     window.pending=new Map();window.seq=0;window.progress=[];
     testWorker.onmessage=({data})=>{if(data.type==='progress'){progress.push(data.message);return;}const done=pending.get(data.id);if(done){pending.delete(data.id);done(data);}};
     window.call=(request)=>new Promise((resolve,reject)=>{
       const id=++seq;const timer=setTimeout(()=>{pending.delete(id);reject(new Error('Worker timed out: '+request.action))},180000);
       pending.set(id,value=>{clearTimeout(timer);resolve(value)});
       const {action,...payload}=request;testWorker.postMessage({id,action,payload});
     });
   });
 }
 async function call(request,expect=true){
   const started=Date.now(); const result=await page.evaluate(r=>window.call(r),request);
   console.log(request.action,result.ok,result.error || '');
   receipts.push({action:request.action,ok:result.ok,seconds:(Date.now()-started)/1000,error:result.error});
   assert.equal(result.ok,expect,JSON.stringify({request,error:result.error,stdout:result.stdout}));return result;
 }
 try{
   await start();await call({action:'init'});
   const cat=await call({action:'catalog'});assert(cat.result.modules.length>=12);
   const all=cat.result.modules.flatMap(m=>m.examples || []);
   const example=id=>{const item=all.find(x=>x.id===id);assert(item,'Example missing '+id);return item.request;};
   const req=example('psd-synchronous-buck-synthetic');
   const stage=await call(req);assert(Math.abs(stage.result.summary.duty-5/12)<1e-12);
   assert(Math.abs(stage.result.waveforms.Q1.current.statistics.rms-1.9399411491289738)<1e-10);
   await call({action:'powerstage.save',project:stage.result.project,path:'projects/browser-t22.json'});
   const restored=await call({action:'powerstage.load',path:'projects/browser-t22.json'});
   assert.equal(restored.result.summary.design_id,stage.result.summary.design_id);
   await call({action:'powerstage.report',project:stage.result.project,path:'exports/browser-t22.html'});
   const report=await call({action:'files.read',path:'exports/browser-t22.html'});assert(report.result.text.includes('T22'));
   const invalid=structuredClone(req);invalid.project.inputs.iout_a=0;await call(invalid,false);
   await call({action:'files.write',path:'../escape.json',text:'blocked'},false);
   for(const id of ['psd-buck-loop','psd-four-switch-buck','psd-active-clamp-flyback','ttpl-sizing','llc-baseline','control-pi']) {const response=await call(example(id));if(id==='psd-buck-loop')assert.equal(response.result.summary.design_id,'3999e680cbe7f7dc5c19');}
   // A real fresh worker/page must recover the project from IndexedDB, not an in-memory JS copy.
   await page.evaluate(()=>testWorker.terminate());await start();
   const reopened=await call({action:'powerstage.load',path:'projects/browser-t22.json'});
   assert.equal(reopened.result.summary.design_id,stage.result.summary.design_id);
   assert.equal(external.length,0,external.join('\n'));
   fs.writeFileSync(path.join(evidence,'browser-engine.json'),JSON.stringify({browser:browser.version(),testedArtifact,viewport:{width:390,height:844},externalRequests:external,localAssetCount:new Set(requests).size,receipts,progress:await page.evaluate(()=>progress)},null,2));
   console.log(JSON.stringify({status:'passed',checks:receipts.length,externalRequests:external.length,localAssetCount:new Set(requests).size}));
 }finally{await browser.close();await new Promise(resolve=>server.close(resolve));}
})().catch(e=>{console.error(e);process.exitCode=1;});
