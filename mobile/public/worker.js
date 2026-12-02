/** Dedicated offline worker. External HTTP requests are rejected, even by dependencies. */
import { createEngine } from './engine.mjs';

const localBase = new URL('.', self.location.href);
function localURL(value) {
  const url = new URL(value, localBase);
  if (url.protocol !== localBase.protocol || url.host !== localBase.host) {
    throw new Error('离线模式拒绝外部网络请求：' + url.protocol + '//' + url.host);
  }
  return url;
}
const nativeFetch = globalThis.fetch.bind(globalThis);
globalThis.fetch = (input, init) => {
  try { localURL(typeof input === 'string' || input instanceof URL ? input : input.url); }
  catch(error) { return Promise.reject(error); }
  return nativeFetch(input, init);
};
if (globalThis.XMLHttpRequest) {
  const open = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function(method, url, ...args) {
    localURL(url);
    return open.call(this, method, url, ...args);
  };
}
// No socket or server-event capability is part of the offline calculation engine.
for (const name of ['WebSocket', 'EventSource', 'WebTransport']) {
  if (globalThis[name]) globalThis[name] = class {
    constructor() { throw new Error('离线计算环境不提供网络连接：' + name); }
  };
}
let enginePromise;
function initialize() {
  enginePromise ||= createEngine({
    baseURL: localBase,
    readAsset: async path => {
      const response = await fetch(new URL(path, localBase));
      if (!response.ok) throw new Error('安装资源读取失败：' + path + ' (' + response.status + ')');
      return new Uint8Array(await response.arrayBuffer());
    },
    onProgress: message=>self.postMessage({type:'progress',message}),
  });
  return enginePromise;
}
let queue = Promise.resolve();
self.onmessage = ({data}) => {
  const {id, action = 'catalog', payload = {}} = data || {};
  queue = queue.then(async()=> {
    try {
      const engine = await initialize();
      const response = action === 'init'
        ? {ok:true, action, result:{runtime:'Pyodide '+engine.manifest.pyodide, python:engine.manifest.python, offline:true, source_sha256:engine.manifest.source_archive_sha256},files:[],stdout:'',warnings:[]}
        : await engine.dispatch({action, ...payload});
      self.postMessage({id,...response});
    } catch (error) {
      self.postMessage({id,ok:false,action,error:{type:error.name || 'RuntimeError',message:String(error.message || error)},result:null,files:[],stdout:'',warnings:[]});
    }
  });
};
