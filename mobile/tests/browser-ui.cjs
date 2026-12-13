/* Exercise installed web UI assets via touch-sized browser; no external service. */
const {chromium}=require('playwright');
const fs=require('node:fs');const path=require('node:path');const http=require('node:http');const assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../dist'), evidence=path.resolve(__dirname,'../../../mobile-evidence');
const origin='http://127.0.0.1:8767';
const crypto=require('node:crypto');
const identity=()=>({source:JSON.parse(fs.readFileSync(path.join(root,'runtime-manifest.json'),'utf8')).source_archive_sha256,index:crypto.createHash('sha256').update(fs.readFileSync(path.join(root,'index.html'))).digest('hex')});
(async()=>{
 fs.mkdirSync(evidence,{recursive:true});const testedArtifact=identity();
 const server=http.createServer((req,res)=>{const pathname=decodeURIComponent(new URL(req.url,origin).pathname);const p=path.resolve(root,'.'+(pathname==='/'?'/index.html':pathname));if(!p.startsWith(root+path.sep)){res.writeHead(403);return res.end();}fs.readFile(p,(err,body)=>{if(err){res.writeHead(404);return res.end();}const types={'.js':'text/javascript','.mjs':'text/javascript','.wasm':'application/wasm','.json':'application/json','.html':'text/html','.css':'text/css'};res.setHeader('Content-Type',types[path.extname(p)]||'application/octet-stream');res.end(body)});});
 await new Promise(resolve=>server.listen(8767,'127.0.0.1',resolve));
 const browser=await chromium.launch({headless:true,executablePath:process.env.MOBILE_BROWSER_BIN,args:['--no-sandbox']});
 const context=await browser.newContext({viewport:{width:390,height:844},deviceScaleFactor:1,hasTouch:true,isMobile:true,acceptDownloads:true});
 const external=[],errors=[],checks=[],downloadFailures=[];
 await context.addInitScript(()=>{window.exportCaptures=[];const original=URL.createObjectURL.bind(URL);URL.createObjectURL=(blob)=>{if(blob instanceof Blob)exportCaptures.push(blob.text());return original(blob)};});
 await context.route('**/*',route=>{const url=new URL(route.request().url());if(url.origin!==origin){external.push(url.href);return route.abort();}return route.continue();});
 const page=await context.newPage();page.setDefaultTimeout(180000);page.on('pageerror',e=>errors.push(e.message));page.on('console',m=>{if(m.type()==='error')console.error(m.text().slice(0,500))});
 async function ready(){await page.locator('#runtime-status.ready').waitFor();}
 async function run(){await page.locator('#run-calculation').click();await page.waitForFunction(()=>document.querySelector('#run-progress').textContent.includes('本机计算完成'));}
 async function noOverflow(name){const size=await page.evaluate(()=>({viewport:innerWidth,body:document.documentElement.scrollWidth}));assert(size.body<=size.viewport+1,JSON.stringify({name,...size}));checks.push(name);}
 try{
  await page.goto(origin);await ready();console.log('UI ready');assert(await page.locator('.module-card').count()>=12);await noOverflow('home-390');await page.screenshot({path:path.join(evidence,'mobile-home-390.png')});
  await page.locator('[data-module="powerstage"]').click();await page.locator('#example-select').selectOption('psd-synchronous-buck-synthetic');await run();console.log('T22 UI calculated');
  assert((await page.locator('#result-content').textContent()).includes('0.416667'));assert((await page.locator('#result-content').textContent()).includes('1.93994'));await noOverflow('T22-390');
  await page.locator('#result-content').scrollIntoViewIfNeeded();await page.screenshot({path:path.join(evidence,'mobile-t22-390.png')});
  const downloadPromise=page.waitForEvent('download');await page.locator('#export-result').click();const download=await downloadPromise;downloadFailures.push(await download.failure());const exported=await page.evaluate(()=>exportCaptures.at(-1));fs.writeFileSync(path.join(evidence,'ui-t22-result.json'),exported);const result=JSON.parse(exported);assert(Math.abs(result.result.summary.duty-5/12)<1e-12);checks.push('UI result export payload');
  await page.locator('#save-project').click();await page.locator('#project-name').fill('T22 离线验算');await page.locator('#confirm-save').click();await page.locator('#save-dialog').waitFor({state:'hidden'});checks.push('save project');
  // Edits invalidate exports before any recalculation.
  await page.locator('input[data-key="iout_a"]').fill('0');assert(await page.locator('#result-actions').isHidden());await page.locator('#run-calculation').click();await page.locator('#input-error:not(.hidden)').waitFor();assert((await page.locator('#input-error').textContent()).includes('CCM'));assert(await page.locator('#result-actions').isHidden());checks.push('invalid CCM rejected; stale exports hidden');
  await page.reload();await ready();await page.locator('[data-view="projects"]').click();const saved=page.locator('.project-card').filter({hasText:'T22 离线验算'});await saved.getByRole('button',{name:'打开',exact:true}).click();await page.waitForFunction(()=>document.querySelector('#run-progress').textContent.includes('本机计算完成'));assert.equal(await page.locator('input[data-key="iout_a"]').inputValue(),'3');checks.push('save/reload/reopen recomputes');
  const htmlPromise=page.waitForEvent('download');await page.locator('#export-report').click();const html=await htmlPromise;downloadFailures.push(await html.failure());const report=await page.evaluate(()=>exportCaptures.at(-1));fs.writeFileSync(path.join(evidence,'ui-t22-report.html'),report);assert(report.includes('T22'));checks.push('UI HTML report export payload');
  await page.locator('#example-select').selectOption('psd-four-switch-buck');await run();checks.push('T23 UI');await page.locator('#example-select').selectOption('psd-active-clamp-flyback');await run();checks.push('T24 UI');
  await page.locator('[data-view="projects"]').click();await page.locator('#project-file').setInputFiles(path.resolve(__dirname,'../../examples/power_stage_design/buck-loop.json'));const old=page.locator('.project-card').filter({hasText:'buck-loop'});await old.getByRole('button',{name:'打开',exact:true}).click();await page.waitForFunction(()=>document.querySelector('#run-progress').textContent.includes('本机计算完成'));assert((await page.locator('#result-content').textContent()).includes('T01'));checks.push('desktop T01 import/recompute');
  for(const width of [360,430,768]){await page.setViewportSize({width,height:844});await noOverflow('workspace-'+width);}
  await page.locator('[data-view="tools"]').click();await page.locator('[data-module="toolbox"]').click();await page.locator('#example-select').selectOption('toolbox.X05');await run();checks.push('RCD calculator through UI');
  await page.locator('[data-view="tools"]').click();await page.locator('[data-module="powerstage"]').click();await page.locator('#example-select').selectOption('psd-psfb-finite-coss');await page.locator('#run-calculation').click();await page.locator('#cancel-calculation').click();await ready();await page.locator('#example-select').selectOption('psd-synchronous-buck-synthetic');await run();checks.push('cancel heavy calculation and recover');
  await page.setViewportSize({width:360,height:800});await page.locator('[data-view="tools"]').click();await noOverflow('home-360');await page.screenshot({path:path.join(evidence,'mobile-home-360.png')});
  await require('./ui-editing-cases.cjs')(page,checks);
  await require('./ui-storage-cases.cjs')(page,checks);
  assert.deepEqual(identity(),testedArtifact,'Build assets changed during test');
  assert.equal(external.length,0,external.join('\n'));assert.deepEqual(errors,[]);fs.writeFileSync(path.join(evidence,'browser-ui.json'),JSON.stringify({browser:browser.version(),testedArtifact,checks,externalRequests:external,pageErrors:errors,downloadFailures,downloadEvidence:'Export payloads are captured at Blob creation; downloadFailures records each browser download outcome. Native Android system file delivery is not verified by this test.'},null,2));console.log(JSON.stringify({status:'passed',checks:checks.length,external:external.length}));
 }catch(e){await page.screenshot({path:path.join(evidence,'ui-failure.png'),fullPage:true}).catch(()=>{});fs.writeFileSync(path.join(evidence,'ui-failure.txt'),String(e)+'\n'+await page.locator('body').innerText());throw e;}
 finally{await browser.close();await new Promise(resolve=>server.close(resolve));}
})().catch(e=>{console.error(e);process.exitCode=1;});
