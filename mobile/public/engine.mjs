/** Same offline Python runtime used by the native WebView and the Node smoke test. */
import { loadPyodide } from './runtime/pyodide.mjs';

export async function createEngine({baseURL, indexURL, readAsset, onProgress = () => {}, persistent = true}) {
  const manifest = JSON.parse(new TextDecoder().decode(await readAsset('runtime-manifest.json')));
  onProgress('正在启动离线 Python 计算环境…');
  const py = await loadPyodide({
    indexURL: indexURL || new URL('runtime/', baseURL).href,
    stdout: () => {}, stderr: text => console.warn(text),
    env: { MPLBACKEND: 'Agg', MPLCONFIGDIR: '/mobilefs/.cache/matplotlib', MOBILE_FS_ROOT: '/mobilefs', PYTHONHASHSEED: '0' }
  });
  py.FS.mkdirTree('/app');
  py.FS.mkdirTree('/mobilefs');
  if (persistent) {
    py.FS.mount(py.FS.filesystems.IDBFS, {}, '/mobilefs');
    await new Promise((resolve, reject) => py.FS.syncfs(true, error => error ? reject(error) : resolve()));
  }
  py.FS.mkdirTree('/mobilefs/.cache/matplotlib');
  const archive = await readAsset('python-source.zip');
  if (globalThis.crypto?.subtle) {
    const digest = [...new Uint8Array(await crypto.subtle.digest('SHA-256', archive))].map(x=>x.toString(16).padStart(2,'0')).join('');
    if (digest !== manifest.source_archive_sha256) throw new Error('本地计算核心完整性校验失败，请重新安装。');
  }
  py.unpackArchive(archive, 'zip', {extractDir: '/app'});
  const site = py.runPython('import sysconfig; sysconfig.get_paths()["purelib"]');
  onProgress('正在载入本地报表与文件格式支持…');
  for (const wheel of manifest.pure_wheels) {
    py.unpackArchive(await readAsset('runtime/' + wheel), 'zip', {extractDir: site});
  }
  py.FS.mkdirTree('/usr/share/fonts/truetype/noto');
  py.FS.writeFile('/usr/share/fonts/truetype/noto/NotoSansSC.ttf', await readAsset('fonts/NotoSansSC[wght].ttf'));
  await py.runPythonAsync(`import sys, os\nsys.path.insert(0, '/app')\nos.environ['MPLBACKEND']='Agg'\nos.environ['MPLCONFIGDIR']='/mobilefs/.cache/matplotlib'\nos.environ['MOBILE_FS_ROOT']='/mobilefs'\nos.chdir('/mobilefs')\nfrom mobile_bridge import dispatch_json`);
  const loaded = new Set();
  async function packages(names) {
    const missing = names.filter(x=>!loaded.has(x));
    if (!missing.length) return;
    onProgress('正在载入本机计算库：' + missing.join('、'));
    await py.loadPackage(missing, {messageCallback:()=>{}, errorCallback:console.error});
    missing.forEach(name=>loaded.add(name));
  }
  async function sync() {
    if (persistent) await new Promise((resolve,reject)=>py.FS.syncfs(false,error=>error?reject(error):resolve()));
  }
  async function dispatch(request) {
    const action = String(request.action || 'catalog');
    if (!['catalog','project.prepare','file.list','file.read','file.write','file.delete','file.import','file.export','files.list','files.read','files.write','files.delete','workspace.list'].includes(action)) {
      // The inexpensive catalogue and project files work before numerical libraries load.
      // All modules share the exact desktop NumPy/SciPy kernels; native libraries are
      // read from the APK/IPA, and never downloaded from a network cache.
      await packages(['numpy','scipy','matplotlib','pandas','click','rich','pydantic']);
      if (/cli|fit|magnet|surrogate|research|pdf|document|import/.test(action)) {
        await packages(manifest.root_packages);
      }
    }
    py.globals.set('_mobile_request_json', JSON.stringify(request));
    let result;
    try { result = JSON.parse(await py.runPythonAsync('dispatch_json(_mobile_request_json)')); }
    finally { py.globals.delete('_mobile_request_json'); }
    await sync();
    return result;
  }
  onProgress('离线计算环境已就绪');
  return {py, manifest, dispatch, sync};
}
