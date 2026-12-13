import { Capacitor } from '@capacitor/core';
import { Filesystem, Directory } from '@capacitor/filesystem';
import { Share } from '@capacitor/share';
import { moduleForRequest, isPowerStageInput } from './project-context.js';
import { schematicImageSource } from './schematic.js';
import { createRuntimeController } from './runtime-controller.js';
import { readProjects, writeProjects, listRecoveryBackups, quarantineAndReset, assertImportEnvelope } from './project-store.js';

const $ = (id) => document.getElementById(id);
const clone = (value) => JSON.parse(JSON.stringify(value));
const escapeHTML = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
const NUMERIC_TRANSPORT_KEY = '_mobile_numeric_types';
const state = { generation: 0, ready: false, busy: false, catalog: null, module: null, request: null, response: null, completedRequest: null, editor: 'form', projectId: null, schema: null };
const palette = ['#176f67', '#c17f29', '#587ab1', '#a65772', '#6c7a41', '#8c66a6'];
let toastTimer;
let licenseEntries = null;
let licenseLoading = false;
let licenseSequence = 0;

function toast(message) {
  clearTimeout(toastTimer);
  $('toast').textContent = message;
  $('toast').classList.remove('hidden');
  toastTimer = setTimeout(() => $('toast').classList.add('hidden'), 4500);
}

function setRuntimeStatus(kind, message) {
  $('runtime-status').className = `runtime-status ${kind}`;
  $('runtime-status').lastElementChild.textContent = message;
}

let runtimeAttempt = 0;
const runtime = createRuntimeController({
  createWorker: () => new Worker(new URL('worker.js', document.baseURI), { type: 'module' }),
  onProgress: (message) => {
    $('boot-message').textContent = message;
    if (state.busy) $('run-progress').textContent = message;
  },
  onFailure: showRuntimeFailure,
});

function call(action, payload = {}) { return runtime.call(action, payload); }

function clearRuntimeBusy() {
  if (state.busy) state.generation++;
  state.ready = false;
  state.busy = false;
  $('run-calculation').disabled = false;
  $('cancel-calculation').classList.add('hidden');
}

function terminateWorker(reason) {
  clearRuntimeBusy();
  $('run-progress').textContent = reason;
  runtime.stop(reason);
}

function showRuntimeFailure(error) {
  clearRuntimeBusy();
  setRuntimeStatus('failed', '核心未就绪');
  const panel = $('boot-panel');
  // Recovery must also be visible while the user is editing a project or file.
  if (panel.parentElement.id === 'tools-view') $('tools-view').before(panel);
  panel.classList.remove('hidden');
  panel.classList.add('error');
  panel.querySelector('.spinner')?.classList.add('hidden');
  $('boot-title').textContent = '离线核心未能继续运行';
  $('boot-message').textContent = `${error.message} 当前输入和已保存项目保留，可重新加载核心后再计算。`;
  $('run-progress').textContent = '离线核心未就绪，请使用上方“重新加载”恢复。';
  if (!$('retry-runtime')) {
    const button = document.createElement('button');
    button.id = 'retry-runtime';
    button.className = 'button secondary';
    button.textContent = '重新加载';
    button.addEventListener('click', startRuntime);
    $('boot-message').after(button);
  }
}

async function startRuntime() {
  const attempt = ++runtimeAttempt;
  clearRuntimeBusy();
  $('retry-runtime')?.remove();
  const panel = $('boot-panel');
  if (panel.parentElement.id === 'tools-view') $('tools-view').before(panel);
  panel.classList.remove('hidden', 'error');
  panel.querySelector('.spinner')?.classList.remove('hidden');
  $('boot-title').textContent = '正在启动离线计算核心';
  $('boot-message').textContent = '运行环境与依赖均来自安装包。';
  setRuntimeStatus('', '正在加载核心');
  try {
    const catalog = await runtime.start();
    if (attempt !== runtimeAttempt) return;
    state.catalog = catalog;
    state.ready = true;
    setRuntimeStatus('ready', '本机离线运行');
    panel.classList.add('hidden');
    renderCatalog();
    renderCapabilities();
    // Rebuilding the catalog must not replace unsaved CLI arguments or the
    // selected example. JSON/form drafts and project identity stay untouched.
    const draft = state.module && { command: $('cli-command').value, args: $('cli-args').value, example: $('example-select').value };
    renderCliCommands();
    if (draft) {
      if ([...$('cli-command').options].some((option) => option.value === draft.command)) $('cli-command').value = draft.command;
      $('cli-args').value = draft.args;
      updateCliHints();
      renderExamples();
      if ([...$('example-select').options].some((option) => option.value === draft.example)) $('example-select').value = draft.example;
    }
    if (location.hash === '#files') await refreshFiles();
  } catch (error) {
    if (attempt !== runtimeAttempt) return;
    runtime.stop(error);
    showRuntimeFailure(error);
  }
}

function renderCatalog() {
  const search = $('tool-search').value.trim().toLowerCase();
  const modules = (state.catalog?.modules || []).filter((module) => `${module.id} ${module.title} ${module.description}`.toLowerCase().includes(search));
  const iconPaths = { powerstage:'M2 15c2-10 6-10 8 0s6 10 8 0 4-10 6-2', llc:'M3 9c5-7 11 7 18 0M3 16c5-7 11 7 18 0', dab:'M3 7h17m-5-4 5 4-5 4M21 18H4m5-4-5 4 5 4', control:'M3 20h19M5 17l6-7 4 3 6-9', codegen:'m8 5-6 7 6 7m8-14 6 7-6 7m-3-16-2 20', database:'M4 4h16v17H4zM7 9h10M7 13h10M7 17h7', default:'M3 5h7v7H3zM15 5h7v7h-7zM3 17h7v5H3zM15 17h7v5h-7z' };
  $('module-grid').replaceChildren();
  modules.forEach((module) => {
    const button = document.createElement('button');
    button.className = 'module-card';
    button.dataset.module = module.id;
    button.innerHTML = `<div class="module-top"><span class="module-icon" aria-hidden="true"><svg viewBox="0 0 26 26"><path d="${iconPaths[module.id] || iconPaths.default}"/></svg></span><span class="module-arrow" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M6 18 18 6M6 6h12v12"/></svg></span></div><h3>${escapeHTML(module.title)}</h3><p class="module-description">${escapeHTML(module.description)}</p><span class="module-count">${module.examples?.length || 0} 个公开算例 · ${module.cli ? '含 CLI 入口' : '本机计算'}</span>`;
    button.addEventListener('click', () => openModule(module));
    $('module-grid').append(button);
  });
  if (!modules.length) $('module-grid').innerHTML = '<p class="no-results">没有匹配的工具，请尝试其他关键词。</p>';
}

function renderCapabilities() {
  const root = $('capability-content');
  root.replaceChildren();
  const limitations = state.catalog?.limitations || [];
  if (limitations.length) {
    const list = document.createElement('ul');
    list.className = 'warning-list';
    limitations.forEach((item) => { const li = document.createElement('li'); li.textContent = typeof item === 'string' ? item : JSON.stringify(item); list.append(li); });
    root.append(list);
  }
  if (state.catalog?.capabilities) root.append(renderTree(state.catalog.capabilities));
}

async function loadLicenses() {
  if (licenseEntries || licenseLoading) return;
  licenseLoading = true;
  $('license-status').textContent = '正在读取安装包内的许可清单…';
  try {
    const response = await fetch(new URL('licenses/index.json', document.baseURI));
    if (!response.ok) throw new Error(`本地许可清单读取失败 (${response.status})`);
    const entries = await response.json();
    if (!Array.isArray(entries)) throw new Error('本地许可清单格式无效。');
    licenseEntries = entries.filter((entry) => typeof entry.package === 'string' && typeof entry.file === 'string');
    $('license-status').textContent = `${licenseEntries.length} 份本地许可文本。选择条目后可阅读全文，无需网络。`;
    filterLicenses();
  } catch (error) { $('license-status').textContent = error.message; }
  finally { licenseLoading = false; }
}

function filterLicenses() {
  const query = $('license-search').value.trim().toLowerCase();
  const selected = $('license-select').value;
  $('license-select').replaceChildren(new Option('选择许可条目', ''));
  (licenseEntries || []).forEach((entry, index) => {
    if (`${entry.package} ${entry.version || ''} ${entry.file}`.toLowerCase().includes(query)) $('license-select').add(new Option(`${entry.package}${entry.version ? ` · ${entry.version}` : ''} — ${entry.file}`, String(index)));
  });
  if ([...$('license-select').options].some((option) => option.value === selected)) $('license-select').value = selected;
}

async function showLicense() {
  const sequence = ++licenseSequence;
  const value = $('license-select').value;
  if (value === '') { $('license-text').textContent = ''; return; }
  const entry = licenseEntries?.[Number(value)];
  if (!entry) return;
  $('license-text').textContent = '正在读取本地文本…';
  try {
    const base = new URL('licenses/', document.baseURI);
    const url = new URL(entry.file, base);
    if (url.origin !== base.origin || url.protocol !== base.protocol || url.host !== base.host || !url.pathname.startsWith(base.pathname) || /[?#]/.test(entry.file)) throw new Error('许可路径超出了本地资源目录。');
    const response = await fetch(url);
    if (!response.ok) throw new Error(`本地许可文本读取失败 (${response.status})`);
    const text = await response.text();
    if (sequence === licenseSequence) $('license-text').textContent = text;
  } catch (error) { if (sequence === licenseSequence) $('license-text').textContent = error.message; }
}

function setView(name) {
  const valid = ['tools', 'workspace', 'projects', 'files'];
  if (!valid.includes(name)) name = 'tools';
  valid.forEach((key) => $(`${key}-view`).classList.toggle('hidden', key !== name));
  document.querySelectorAll('[data-view]').forEach((link) => {
    const active = link.dataset.view === (name === 'workspace' ? 'tools' : name);
    link.classList.toggle('active', active);
    if (active) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current');
  });
  if (name === 'projects') renderProjects();
  if (name === 'files') refreshFiles().catch((error) => toast(error.message));
  window.scrollTo({ top: 0, behavior: 'instant' });
}

function route() {
  const view = location.hash.replace('#', '') || 'tools';
  setView(view === 'workspace' && !state.module ? 'tools' : view);
}

async function openModule(module, request = null, projectId = null) {
  module = request ? moduleForRequest(state.catalog, request, module.id) || module : module;
  state.generation++;
  state.module = module;
  state.projectId = projectId;
  state.response = null;
  state.completedRequest = null;
  $('workspace-title').textContent = module.title;
  $('module-description').textContent = module.description;
  $('module-eyebrow').textContent = `OFFLINE WORKSPACE · ${module.id.toUpperCase()}`;
  $('result-empty').classList.remove('hidden');
  $('result-content').classList.add('hidden');
  $('result-actions').classList.add('hidden');
  $('input-error').classList.add('hidden');
  $('run-progress').textContent = '参数确认后运行计算。';
  renderExamples();
  const example = module.examples?.[0];
  state.schema = example?.schema || null;
  if (request) state.request = clone(request);
  else if (example?.request) state.request = clone(example.request);
  else if (example) {
    try { state.request = (await call('example', { id: example.id })).result.request; }
    catch (error) { toast(error.message); state.request = { action: module.actions?.[0] || 'catalog' }; }
  } else state.request = { action: module.actions?.find((action) => action !== 'cli') || 'cli', ...(module.cli ? { command: module.cli.command, args: ['--help'] } : {}) };
  $('example-select').value = request ? '' : example?.id || '';
  syncRequestEditor();
  renderForm();
  renderCliCommands();
  setEditor(state.request.action === 'cli' ? 'cli' : 'form', false);
  location.hash = 'workspace';
  setView('workspace');
}

function renderExamples() {
  $('example-select').replaceChildren(new Option('选择一个算例', ''));
  (state.module?.examples || []).forEach((example) => $('example-select').add(new Option(example.title || example.id, example.id)));
}

function syncRequestEditor() { $('request-json').value = JSON.stringify(state.request, null, 2); }

function adoptRequestModule(request) {
  const module = moduleForRequest(state.catalog, request, state.module?.id);
  if (!module) throw new Error('此请求没有已注册的手机工具入口。请核对 action 或 CLI 命令。');
  if (module.id === state.module?.id) return;
  state.module = module;
  state.projectId = null;
  state.schema = null;
  $('workspace-title').textContent = module.title;
  $('module-description').textContent = module.description;
  $('module-eyebrow').textContent = `OFFLINE WORKSPACE · ${module.id.toUpperCase()}`;
  renderExamples();
}

function parseRequestEditor() {
  const request = JSON.parse($('request-json').value);
  if (!request || typeof request !== 'object' || Array.isArray(request) || typeof request.action !== 'string') throw new Error('JSON 请求必须是包含 action 字符串的对象。');
  state.request = request;
  return request;
}

function fieldContainer() {
  const request = state.request || {};
  if (request.project?.inputs) return request.project.inputs;
  if (request.inputs) return request.inputs;
  for (const key of ['spec', 'config', 'params', 'payload']) if (request[key] && typeof request[key] === 'object' && !Array.isArray(request[key])) return request[key];
  return request;
}

const fieldMeta = {
  vin_v: ['输入电压', 'V', 1], vout_v: ['输出电压', 'V', 1], iout_a: ['输出电流', 'A', 1],
  fsw_hz: ['开关频率', 'kHz', 1000], inductance_h: ['电感 / 励磁电感', 'µH', 1e-6], capacitance_f: ['输出电容', 'µF', 1e-6],
  turns_ratio_np_ns: ['变压器匝比 Np/Ns', '', 1], diode_drop_v: ['二极管压降', 'V', 1], dead_time_s: ['死区时间', 'ns', 1e-9],
  leakage_inductance_h: ['漏感', 'µH', 1e-6], magnetizing_inductance_h: ['励磁电感', 'µH', 1e-6],
  vbus_nom_v: ['标称母线电压', 'V', 1], vbus_min_normal_v: ['最低母线电压', 'V', 1], vbus_max_v: ['最高母线电压', 'V', 1],
  pout_w: ['输出功率', 'W', 1], resonant_frequency_hz: ['谐振频率', 'kHz', 1000], minimum_frequency_hz: ['最低频率', 'kHz', 1000], maximum_frequency_hz: ['最高频率', 'kHz', 1000],
  ln_ratio: ['电感比 Lm/Lr', '', 1], q_full_load: ['满载品质因数 Q', '', 1], primary_turns: ['原边匝数', '', 1], secondary_turns: ['副边匝数', '', 1],
  user_lr_h: ['谐振电感 Lr', 'µH', 1e-6], user_cr_f: ['谐振电容 Cr', 'nF', 1e-9], user_lm_h: ['励磁电感 Lm', 'µH', 1e-6],
  junction_temperature_c: ['工作结温', '°C', 1], gate_voltage_v: ['栅极电压', 'V', 1], gate_resistance_ohm: ['栅极电阻', 'Ω', 1],
  voltage_rating_v: ['额定耐压', 'V', 1], current_rating_a: ['额定电流', 'A', 1], rds_on_ohm: ['RDS(on)', 'mΩ', .001],
  rds_reference_temperature_c: ['RDS(on) 参考温度', '°C', 1], rds_reference_gate_voltage_v: ['RDS(on) 参考 Vgs', 'V', 1],
  rds_temperature_coefficient_per_c: ['RDS(on) 温度系数', '1/°C', 1], eon_j: ['开通能量 Eon', 'µJ', 1e-6], eoff_j: ['关断能量 Eoff', 'µJ', 1e-6],
  reference_voltage_v: ['测试电压', 'V', 1], reference_current_a: ['测试电流', 'A', 1], reference_temperature_c: ['测试温度', '°C', 1],
  reference_gate_voltage_v: ['测试 Vgs', 'V', 1], reference_gate_resistance_ohm: ['测试栅极电阻', 'Ω', 1],
  part_number: ['器件型号', '', 1], data_kind: ['数据类型', '', 1], source_url: ['公开资料链接', '', 1], source_note: ['数据来源与参考条件', '', 1],
  rds_temperature_note: ['温度关系依据', '', 1], scaling_assumption: ['能量缩放假设', '', 1], energy_scope: ['能量覆盖范围', '', 1],
};

const objectTitles = { synchronous_buck_devices:'Q1 / Q2 独立器件数据', switch_devices:'各开关独立器件数据', switching:'Eon / Eoff 与测试条件', project:'工程参数', inputs:'模型输入', four_switch_options:'四开关控制设置', active_clamp_options:'有源钳位设置', loop_settings:'环路设置', loop_request:'环路请求', spec:'设计规格', config:'分析设置', params:'完整参数' };
const knownEnums = { data_kind:['datasheet','synthetic'], mode:['auto','CCM','DCM','BCM'], modulation:['auto','buck','boost','buck_boost'], primary_topology:['HALF_BRIDGE','FULL_BRIDGE'], parameter_mode:['AUTO_DESIGN','USER_DEFINED'] };
const nullTemplates = { switching: {eon_j:null,eoff_j:null,reference_voltage_v:null,reference_current_a:null,reference_temperature_c:null,reference_gate_voltage_v:null,reference_gate_resistance_ohm:null,source_url:null,source_note:null,scaling_assumption:null,energy_scope:null} };

function nestedField(parent, key, value, path = [], schema = {}) {
  const [title, unit, scale] = fieldMeta[key] || [schema.title || objectTitles[key] || key, '', 1];
  const holder = document.createElement('div'); holder.className = 'nested-field';
  const change = (next) => { parent[key] = next; syncRequestEditor(); markEdited(); };
  if (value !== null && typeof value === 'object') {
    const details = document.createElement('details'); details.className = 'parameter-group'; details.open = path.length < 1;
    const summary = document.createElement('summary'); summary.textContent = `${objectTitles[key] || title}${Array.isArray(value) ? ` (${value.length})` : ''}`; details.append(summary);
    const body = document.createElement('div'); body.className = 'parameter-group-body';
    if (Array.isArray(value)) {
      if(value.length<=30 && value.every((item)=>item&&typeof item==='object'&&!Array.isArray(item))){
        value.forEach((item,index)=>body.append(nestedField(value,index,item,[...path,key],schema.items||{})));
        const note=document.createElement('p');note.className='field-note';note.textContent='可逐项修改。增减数组项请使用完整 JSON。';body.append(note);
      }else{
        const textarea = document.createElement('textarea'); textarea.className = 'code-editor short'; textarea.setAttribute('aria-label',title); textarea.value = JSON.stringify(value,null,2);
        textarea.addEventListener('input',()=>{try{const next=JSON.parse(textarea.value);if(!Array.isArray(next))throw new Error();textarea.setCustomValidity('');change(next);}catch{textarea.setCustomValidity('请输入有效的 JSON 数组。');markEdited();}});body.append(textarea);
      }
    } else Object.entries(value).filter(([child])=>child!==NUMERIC_TRANSPORT_KEY).forEach(([child, item]) => body.append(nestedField(value,child,item,[...path,key],schema.properties?.[child] || {})));
    details.append(body);holder.append(details);return holder;
  }
  const label = document.createElement('label'); label.className='field';label.append(document.createTextNode(title));
  if(unit){const span=document.createElement('span');span.className='unit';span.textContent=unit;label.append(span);}
  const nullable = value === null || schema.nullable || schema.type?.includes?.('null') || /(?:rating|rds_|temperature|gate_|eon_|eoff_|reference_)/.test(key);
  if (value === null) {
    const select=document.createElement('select'); select.add(new Option('未知 / 未提供 (null)','null'));
    const isText=/note|url|assumption|scope|number|name/.test(key);
    select.add(new Option(nullTemplates[key] ? '填写测试条件' : isText ? '填写文本' : '填写数值',nullTemplates[key]?'object':isText?'string':'number'));
    select.addEventListener('change',()=>{if(select.value==='null')return;const next=select.value==='object'?clone(nullTemplates[key]):select.value==='string'?'':null; if(select.value==='number'){renderNullableNumber(holder,parent,key,title,unit,scale,change);return;}change(next);holder.replaceWith(nestedField(parent,key,next,path,schema));});label.append(select);holder.append(label);return holder;
  }
  let input;
  const enumValues=schema.enum || knownEnums[key];
  if (enumValues || typeof value === 'boolean') {
    input=document.createElement('select');const options=enumValues || [true,false];options.forEach((option)=>input.add(new Option(typeof option==='boolean'?(option?'是':'否'):String(option),String(option))));if(!options.map(String).includes(String(value)))input.add(new Option(String(value),String(value)));input.value=String(value);
    input.addEventListener('change',()=>change(typeof value==='boolean'?input.value==='true':typeof value==='number'?Number(input.value):input.value));
  } else if (typeof value === 'string' && (value.length>85 || /note|assumption|scope/.test(key))) {
    input=document.createElement('textarea');input.rows=3;input.value=value;input.addEventListener('input',()=>change(input.value));
  } else {
    input=document.createElement('input');input.type=typeof value==='number'?'number':'text';input.value=typeof value==='number'?Number((value/scale).toPrecision(12)):value;
    if(input.type==='number'){input.step='any';input.inputMode='decimal';}
    input.addEventListener('input',()=>{if(typeof value==='number'){if(!input.value.trim()||!Number.isFinite(Number(input.value))){input.setCustomValidity('请输入有限数值，未知值请使用“设为未知”。');markEdited();return;}input.setCustomValidity('');change(Number(input.value)*scale);}else change(input.value);});
  }
  input.dataset.path=[...path,key].join('.');label.append(input);holder.append(label);
  if(nullable){const reset=document.createElement('button');reset.type='button';reset.className='null-reset';reset.textContent='设为未知 (null)';reset.addEventListener('click',()=>{change(null);holder.replaceWith(nestedField(parent,key,null,path,schema));});holder.append(reset);}
  return holder;
}

function renderNullableNumber(holder,parent,key,title,unit,scale,change){
  holder.replaceChildren();const label=document.createElement('label');label.className='field';label.textContent=`${title}${unit?` (${unit})`:''}`;const input=document.createElement('input');input.type='number';input.step='any';input.inputMode='decimal';input.placeholder='未知；输入有效数值后才会更新';
  input.addEventListener('input',()=>{if(!input.value.trim()){input.setCustomValidity('');change(null);return;}if(!Number.isFinite(Number(input.value))){input.setCustomValidity('请输入有限数值。');return;}input.setCustomValidity('');change(Number(input.value)*scale);});label.append(input);holder.append(label);input.focus();
}

function renderForm() {
  const root = $('parameter-fields');
  root.replaceChildren();
  const params = fieldContainer();
  const powerStage = isPowerStageInput(params);
  const grid = document.createElement('div');
  grid.className = 'field-grid';
  const specialKeys = ['action', 'sample_count', 'path', NUMERIC_TRANSPORT_KEY, ...(powerStage ? ['topology','mode'] : [])];
  const keys = Object.keys(params).filter((key) => !specialKeys.includes(key) && ['number', 'string', 'boolean'].includes(typeof params[key]));
  if (powerStage) {
    const label = document.createElement('label'); label.className = 'field wide'; label.textContent = '功率拓扑';
    const select = document.createElement('select'); select.id = 'topology-select';
    const names = { T01:'Buck 二极管降压',T02:'Boost 升压',T03:'反相 Buck-Boost',T04:'Fly-Buck',T05:'双开关 Buck-Boost',T06:'SEPIC',T07:'ZETA',T08:'Ćuk',T09:'Flyback 反激',T10:'双开关反激',T11:'QR 准谐振反激',T12:'有源钳位正激',T13:'Forward 正激',T14:'双开关正激',T15:'Half Bridge 半桥',T16:'Push-Pull 推挽',T17:'Full Bridge 全桥',T18:'移相全桥',T19:'串联电容 Buck',T22:'同步 Buck',T23:'四开关非反相 Buck-Boost',T24:'有源钳位反激' };
    Object.entries(names).forEach(([id,title]) => select.add(new Option(`${id} · ${title}`, id)));
    select.value = params.topology;
    select.addEventListener('change', () => { params.topology = select.value; syncRequestEditor(); markEdited(); });
    label.append(select); grid.append(label);
  }
  keys.forEach((key) => {
    const value = params[key];
    const [title, unit, scale] = fieldMeta[key] || [key, '', 1];
    const label = document.createElement('label'); label.className = 'field';
    if (typeof value === 'string') label.classList.add('wide');
    label.append(document.createTextNode(title));
    if (unit) { const unitLabel = document.createElement('span'); unitLabel.className = 'unit'; unitLabel.textContent = unit; label.append(unitLabel); }
    let input;
    if (typeof value === 'boolean') {
      input = document.createElement('select'); input.add(new Option('是', 'true')); input.add(new Option('否', 'false')); input.value = String(value);
    } else {
      input = document.createElement('input'); input.type = typeof value === 'number' ? 'number' : 'text';
      if (input.type === 'number') { input.step = 'any'; input.inputMode = 'decimal'; }
      input.value = typeof value === 'number' ? Number((value / scale).toPrecision(12)) : value;
    }
    input.dataset.key = key;
    input.addEventListener('input', () => {
      if (typeof value === 'number') {
        const next = Number(input.value);
        if (!input.value.trim() || !Number.isFinite(next)) { input.setCustomValidity('请输入有限数值。'); markEdited(); return; }
        input.setCustomValidity(''); params[key] = next * scale;
      } else params[key] = typeof value === 'boolean' ? input.value === 'true' : input.value;
      syncRequestEditor(); markEdited();
    });
    label.append(input); grid.append(label);
  });
  if (powerStage && typeof params.mode === 'string') {
    const label = document.createElement('label'); label.className = 'field'; label.textContent = '工作模式';
    const select = document.createElement('select'); ['auto', 'CCM', 'DCM', 'BCM'].forEach((mode) => select.add(new Option(mode === 'auto' ? '自动判定' : mode, mode)));
    select.value = params.mode.toLowerCase() === 'auto' ? 'auto' : params.mode.toUpperCase();
    select.addEventListener('change', () => { params.mode = select.value; syncRequestEditor(); markEdited(); }); label.append(select); grid.append(label);
  }
  root.append(grid);
  // Render every remaining parameter, including independent device records.
  // Null is an explicit unknown state; an empty numeric input never becomes 0.
  const extra=document.createElement('div');extra.className='extra-parameters';
  const skip=new Set([...keys,...(powerStage?['topology','mode']:[])]);
  const primarySchema=state.schema?.properties?.params || state.schema?.properties?.inputs || state.schema || {};
  Object.entries(params).filter(([key])=>!skip.has(key)&&!['action','sample_count','path',NUMERIC_TRANSPORT_KEY].includes(key)).forEach(([key,value])=>extra.append(nestedField(params,key,value,[],primarySchema.properties?.[key]||{})));
  function extrasFrom(object,path=[]){Object.entries(object).forEach(([key,value])=>{if(key==='action'||key===NUMERIC_TRANSPORT_KEY||value===params)return;if(value&&typeof value==='object'&&!Array.isArray(value)&&Object.values(value).includes(params)){extrasFrom(value,[...path,key]);return;}if(['schema','schema_version','toolkit_version','model_revision','saved_at','result_identity','result_policy'].includes(key))return;extra.append(nestedField(object,key,value,path));});}
  if(params!==state.request)extrasFrom(state.request);
  if(extra.children.length){const details=document.createElement('details');details.className='parameter-group';const summary=document.createElement('summary');summary.textContent='高级参数与独立器件数据';details.append(summary,extra);root.append(details);}
  if (!grid.children.length && !extra.children.length) root.insertAdjacentHTML('beforeend','<div class="notice">此工具使用完整 JSON 或 CLI 输入。请加载算例，然后切换到对应编辑方式。</div>');
  $('form-note').textContent = powerStage ? 'T20/T21 请进入 LLC 工具。高级拓扑参数、独立器件数据和参考条件可展开编辑；切换拓扑后需核对其专属参数。' : '可展开高级参数逐项修改。数组增减和完整请求也可在 JSON 中编辑。';
}

function markEdited() {
  state.generation++;
  $('example-select').value = '';
  if (state.response) $('run-progress').textContent = '输入已修改，下方保留上一次结果。请重新计算。';
  state.response = null;
  state.completedRequest = null;
  $('result-actions').classList.add('hidden');
}

function setEditor(editor, sync = true) {
  if (sync && state.editor === 'json') {
    try { parseRequestEditor(); renderForm(); }
    catch (error) { showInputError(error.message); return; }
  }
  if(sync && editor!==state.editor && (editor==='cli'||state.editor==='cli'))markEdited();
  state.editor = editor;
  ['form', 'json', 'cli'].forEach((name) => {
    $(`${name}-editor`).classList.toggle('hidden', name !== editor);
    $(`${name}-tab`).classList.toggle('active', name === editor);
    $(`${name}-tab`).setAttribute('aria-selected', String(name === editor));
  });
  $('input-error').classList.add('hidden');
}

function renderCliCommands() {
  const commands = (state.catalog?.modules || []).flatMap((module) => [module.cli?.command,...(module.examples||[]).filter((example)=>example.request?.action==='cli').map((example)=>example.request.command)]).filter(Boolean);
  const old = $('cli-command').value;
  $('cli-command').replaceChildren();
  const seen = new Set();
  commands.forEach((command) => { if (!seen.has(command)) { $('cli-command').add(new Option(command, command)); seen.add(command); } });
  if(state.request?.action==='cli'&&state.request.command&&!seen.has(state.request.command)){$('cli-command').add(new Option(state.request.command,state.request.command));seen.add(state.request.command);}
  const preferred = state.request?.command || state.module?.cli?.command || old;
  if (seen.has(preferred)) $('cli-command').value = preferred;
  if (state.request?.action === 'cli') $('cli-args').value = (state.request.args || ['--help']).map((arg) => /\s/.test(arg) ? JSON.stringify(arg) : arg).join(' ');
  else $('cli-args').value = '--help';
  updateCliHints();
}

function updateCliHints() {
  const module = (state.catalog?.modules || []).find((item) => item.cli?.command === $('cli-command').value);
  const commands = module?.cli?.commands;
  $('cli-hints').textContent = commands?.length ? `子命令：${commands.join(' · ')}` : '使用 --help 查看当前工具支持的参数。';
}

export function splitArgs(text) {
  const tokens = []; let token = '', quote = '', escaped = false, started = false;
  for (const char of text) {
    if (escaped) { token += char; escaped = false; started = true; continue; }
    if (char === '\\' && quote !== "'") { escaped = true; started = true; continue; }
    if (quote) { if (char === quote) quote = ''; else token += char; started = true; continue; }
    if (char === '"' || char === "'") { quote = char; started = true; continue; }
    if (/\s/.test(char)) { if (started) { tokens.push(token); token = ''; started = false; } }
    else { token += char; started = true; }
  }
  if (quote || escaped) throw new Error('CLI 参数中的引号或转义不完整。');
  if (started) tokens.push(token);
  return tokens;
}

function currentRequest() {
  if (state.editor === 'cli') {
    if (!$('cli-command').value) throw new Error('此工具没有可用的 CLI 入口。');
    return { ...(state.request?.action==='cli'?clone(state.request):{}), action: 'cli', command: $('cli-command').value, args: splitArgs($('cli-args').value) };
  }
  if (state.editor === 'json') return parseRequestEditor();
  const invalid = [...$('form-editor').querySelectorAll('input,textarea')].find((input) => !input.checkValidity());
  if (invalid) { invalid.reportValidity(); throw new Error('请修正标出的输入参数。'); }
  return clone(state.request);
}

function showInputError(message) { $('input-error').textContent = message; $('input-error').classList.remove('hidden'); }

async function runCalculation() {
  if (state.busy) return;
  if (!state.ready) { showInputError('离线核心尚未就绪，请使用上方“重新加载”恢复。'); return; }
  let request;
  try { request = currentRequest(); adoptRequestModule(request); } catch (error) { showInputError(error.message); return; }
  state.request = clone(request); syncRequestEditor(); renderForm();
  const generation=state.generation;
  state.response=null;
  state.completedRequest=null;
  $('result-actions').classList.add('hidden');
  state.busy = true;
  $('input-error').classList.add('hidden');
  $('run-calculation').disabled = true;
  $('cancel-calculation').classList.remove('hidden');
  $('run-progress').textContent = '正在本机计算… 大型分析可能需要较长时间。';
  const started = performance.now();
  try {
    const { action, ...payload } = request;
    const response = await call(action, payload);
    if(generation!==state.generation){toast('计算期间输入已改变，旧请求的结果已丢弃。请重新计算。');return;}
    state.response = response;
    state.completedRequest = clone(request);
    renderResult(response);
    $('run-progress').textContent = `本机计算完成 · ${((performance.now() - started) / 1000).toFixed(2)} 秒`;
  } catch (error) {
    if(generation!==state.generation)return;
    showInputError(error.message);
    $('run-progress').textContent = '此次计算未完成。未生成新的有效结果。';
    if (error.detail?.stdout) {
      const pre = document.createElement('pre'); pre.className = 'stdout'; pre.textContent = error.detail.stdout; $('input-error').append(pre);
    }
  } finally {
    state.busy = false;
    $('run-calculation').disabled = false;
    $('cancel-calculation').classList.add('hidden');
  }
}

function formatNumber(value, digits = 6) {
  if (value === null || value === undefined) return '未知 / 未提供';
  if (typeof value !== 'number') return String(value);
  if (!Number.isFinite(value)) return '非有限值';
  if (value === 0) return '0';
  if (Math.abs(value) < .0001 || Math.abs(value) >= 1e7) return value.toExponential(4);
  return Number(value.toPrecision(digits)).toLocaleString('en-US', { maximumFractionDigits: 8 });
}

const metricNames = {
  inductor_ripple_pp_a: ['电感纹波 ΔIL', 'A'], input_current_mean_a: ['输入平均电流', 'A'], input_power_w: ['输入功率', 'W'], output_power_w: ['输出功率', 'W'], output_voltage_ripple_pp_v: ['输出电压纹波', 'V'], output_ripple_pp_v: ['输出电压纹波', 'V'], duty: ['占空比', ''], total_conduction_loss_w: ['导通损耗合计', 'W'], modeled_loss_w: ['已建模损耗', 'W'], current_rms_a: ['电流 RMS', 'A'], voltage_max_v: ['峰值电压', 'V'], efficiency: ['效率', ''], efficiency_pct: ['效率', '%'], f_hz: ['频率', 'Hz'], power_w: ['功率', 'W'], loss_w: ['损耗', 'W'], phase_margin_deg: ['相位裕量', '°'], gain_margin_db: ['增益裕量', 'dB'], crossover_frequency_hz: ['穿越频率', 'Hz'],
};
Object.assign(metricNames,{output_ripple_pp_v:['输出纹波 ΔV','V'],output_voltage_signed_v:['输出端电压','V'],actual_switching_frequency_hz:['实际开关频率','Hz']});

function appendMetrics(parent, values) {
  const entries = Object.entries(values || {}).filter(([,value]) => typeof value === 'number' || value === null).slice(0, 18);
  if (!entries.length) return;
  const grid = document.createElement('div'); grid.className = 'metric-grid';
  entries.forEach(([key,value]) => {
    const [label,unit] = metricNames[key] || [key, ''];
    const card = document.createElement('div'); card.className = 'metric';
    card.innerHTML = `<span class="metric-label">${escapeHTML(label)}</span><span class="metric-value">${escapeHTML(formatNumber(value))}</span>${unit ? `<span class="metric-unit">${escapeHTML(unit)}</span>` : ''}`;
    grid.append(card);
  }); parent.append(grid);
}

function heading(parent, title) { const h = document.createElement('h3'); h.className = 'result-subtitle'; h.textContent = title; parent.append(h); }

function appendNotes(parent, title, items, className = '') {
  if (!items || !items.length) return;
  const details = document.createElement('details'); details.className = `result-details ${className}`; details.open = className === 'warning';
  const summary = document.createElement('summary'); summary.textContent = `${title} (${items.length})`; details.append(summary);
  const ul = document.createElement('ul'); items.forEach((item) => { const li = document.createElement('li'); li.textContent = typeof item === 'string' ? item : JSON.stringify(item); ul.append(li); });
  details.append(ul); parent.append(details);
}

function renderResult(response) {
  const root = $('result-content'); root.replaceChildren();
  $('result-empty').classList.add('hidden'); root.classList.remove('hidden'); $('result-actions').classList.remove('hidden');
  const data = response.result || {};
  const summary = data.summary || data;
  const badges = document.createElement('div');
  const badgeText = [summary.topology_id, summary.mode, '本机计算完成'].filter(Boolean);
  badges.innerHTML = badgeText.map((text) => `<span class="result-badge"><i></i>${escapeHTML(text)}</span>`).join(''); root.append(badges);
  const warnings = [...(response.warnings || []), ...(summary.warnings || [])];
  appendNotes(root, '模型提示与限制', [...new Set(warnings.map((item) => typeof item === 'string' ? item : JSON.stringify(item)))], 'warning');
  if (data.schematic_svg) {
    const details = document.createElement('details'); details.className = 'schematic-card';
    const title = document.createElement('summary'); title.textContent = `${summary.topology_id || ''} 原理图 · 查看器件位置`; details.append(title);
    try {
      const img = document.createElement('img'); img.className = 'schematic-image'; img.alt = `${summary.topology_id || ''} 功率级原理图，器件编号对应下方波形和应力表`; img.src = schematicImageSource(data.schematic_svg);
      const note = document.createElement('p'); note.className = 'field-note'; note.textContent = '器件编号与下方波形、应力表一致。此图展示当前计算模型，不是生产接线图。';
      details.append(img, note);
    } catch (error) { const note = document.createElement('p'); note.className = 'field-note'; note.textContent = error.message; details.append(note); }
    root.append(details);
  }
  const metrics=summary.metrics || data.metrics || {};
  if(summary.topology_id){
    const keyMetrics={duty:summary.duty};
    ['inductor_ripple_pp_a','input_current_mean_a','input_power_w','output_power_w','output_ripple_pp_v','output_voltage_signed_v','actual_switching_frequency_hz'].forEach((key)=>{if(key in metrics)keyMetrics[key]=metrics[key];});
    appendMetrics(root,keyMetrics);
    const note=document.createElement('p');note.className='field-note';note.textContent='功率级结果遵循当前理想模型；输入输出功率关系不表示真实效率。器件损耗单独评估，缺失项目保持未知。';root.append(note);
  }else appendMetrics(root, { ...(summary.duty !== undefined ? { duty: summary.duty } : {}), ...metrics });
  if (!summary.metrics && !data.metrics) appendMetrics(root, summary);
  if (summary.stress) {
    heading(root, '器件应力');
    const wrap = document.createElement('div'); wrap.className = 'table-wrap';
    wrap.innerHTML = `<table><thead><tr><th>器件</th><th>I min / max (A)</th><th>I RMS (A)</th><th>V max (V)</th></tr></thead><tbody>${Object.entries(summary.stress).map(([name,value]) => `<tr><td>${escapeHTML(name)}</td><td>${escapeHTML(formatNumber(value.current_min_a))} / ${escapeHTML(formatNumber(value.current_max_a))}</td><td>${escapeHTML(formatNumber(value.current_rms_a))}</td><td>${escapeHTML(formatNumber(value.voltage_max_v))}</td></tr>`).join('')}</tbody></table>`;
    root.append(wrap);
  }
  if (data.losses) { heading(root, '器件损耗与依据'); root.append(renderTree(data.losses)); }
  let plots = data.plots || [];
  if (!plots.length && data.waveforms) {
    plots = Object.entries(data.waveforms).filter(([key]) => /^(Q|L|Cout)/.test(key)).flatMap(([name,wave]) => ['current','voltage'].filter((type) => wave[type]?.x?.length).map((type) => ({ title: `${name} ${type === 'current' ? '电流' : '电压'} · ${wave.label || ''}`, x: wave[type].x.map((x) => x * 1e6), x_label: '时间 (µs)', traces: [{ name, y: wave[type].y, unit: type === 'current' ? 'A' : 'V' }] })));
  }
  if (plots.length) heading(root, '波形与曲线');
  plots.slice(0, 24).forEach((plot) => root.append(renderChart(plot)));
  appendNotes(root, '计算假设', summary.assumptions || []);
  if (response.stdout) { heading(root, 'CLI 输出'); const pre = document.createElement('pre'); pre.className = 'stdout'; pre.textContent = response.stdout; root.append(pre); }
  if (response.files?.length) { heading(root, '工作区文件（含历史文件）'); const files = document.createElement('div'); files.className = 'artifact-buttons'; response.files.forEach((file) => { const button = document.createElement('button'); button.className = 'button secondary'; button.textContent = `⇩ ${file.path.split('/').pop()}`; button.addEventListener('click', () => exportWorkspaceFile(file.path).catch((error) => toast(error.message))); files.append(button); }); root.append(files); }
  if (!summary.stress && !plots.length && !response.stdout) { heading(root, '详细结果'); root.append(renderTree(data)); }
  const details = document.createElement('details'); details.className = 'result-details';
  const title = document.createElement('summary'); title.textContent = '完整计算数据与来源';
  const pre = document.createElement('pre'); pre.textContent = JSON.stringify(data, null, 2); details.append(title,pre); root.append(details);
}

function renderChart(plot) {
  const figure = document.createElement('figure'); figure.className = 'chart-card'; figure.style.marginLeft = '0'; figure.style.marginRight = '0';
  const title = document.createElement('h3'); title.textContent = plot.title || '曲线'; figure.append(title);
  const traces = (plot.traces || []).filter((trace) => Array.isArray(trace.y));
  const xs = Array.isArray(plot.x) ? plot.x : traces[0]?.y.map((_,i) => i) || [];
  const logarithmic=plot.x_scale==='log';
  const finiteX = xs.filter((x)=>Number.isFinite(x)&&(!logarithmic||x>0)); const allY = traces.flatMap((trace) => trace.y.filter(Number.isFinite));
  if (!finiteX.length || !allY.length) { const p = document.createElement('p'); p.textContent = '此曲线没有有限数值可显示。'; figure.append(p); return figure; }
  const xmin = finiteX.reduce((a,b)=>Math.min(a,b),Infinity), xmax = finiteX.reduce((a,b)=>Math.max(a,b),-Infinity); let ymin = allY.reduce((a,b)=>Math.min(a,b),Infinity), ymax = allY.reduce((a,b)=>Math.max(a,b),-Infinity);
  if (ymin === ymax) { const pad = Math.max(Math.abs(ymin) * .1, .1); ymin -= pad; ymax += pad; }
  else { const pad = (ymax-ymin)*.08; ymin -= pad; ymax += pad; }
  const width = 570, height = 245, left = 56, right = 12, top = 17, bottom = 38;
  const transformX=(x)=>logarithmic?Math.log10(x):x;
  const sx = (x) => left+(transformX(x)-transformX(xmin))/(transformX(xmax)-transformX(xmin) || 1)*(width-left-right), sy = (y) => height-bottom-(y-ymin)/(ymax-ymin)*(height-top-bottom);
  let grid = '';
  for (let i=0;i<5;i++) { const y=ymin+(ymax-ymin)*i/4; grid += `<line x1="${left}" x2="${width-right}" y1="${sy(y)}" y2="${sy(y)}" stroke="#e6ece6"/><text x="${left-8}" y="${sy(y)+4}" text-anchor="end" font-size="10" fill="#738680">${escapeHTML(formatNumber(y,4))}</text>`; }
  for (let i=0;i<5;i++) { const x=logarithmic?10**(Math.log10(xmin)+(Math.log10(xmax)-Math.log10(xmin))*i/4):xmin+(xmax-xmin)*i/4; grid += `<text x="${sx(x)}" y="${height-17}" text-anchor="middle" font-size="10" fill="#738680">${escapeHTML(formatNumber(x,4))}</text>`; }
  const lines = traces.map((trace,index) => {
    let path = '', gap = true;
    trace.y.forEach((y,i) => { const x = xs[i]; if (!Number.isFinite(x) || !Number.isFinite(y) || (logarithmic&&x<=0)) { gap=true; return; } path += `${gap?'M':'L'}${sx(x).toFixed(2)},${sy(y).toFixed(2)} `; gap=false; });
    return `<path d="${path}" fill="none" stroke="${palette[index%palette.length]}" stroke-width="1.8" vector-effect="non-scaling-stroke"/>`;
  }).join('');
  const svg = `<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${escapeHTML(plot.title || '计算曲线')}">${grid}${lines}</svg>`;
  figure.insertAdjacentHTML('beforeend',svg);
  const legend = document.createElement('div'); legend.className='chart-legend'; legend.innerHTML=traces.map((trace,index)=>`<span><i style="background:${palette[index%palette.length]}"></i>${escapeHTML(trace.name || `曲线 ${index+1}`)}${trace.unit ? ` (${escapeHTML(trace.unit)})` : ''}</span>`).join(''); figure.append(legend);
  const caption=document.createElement('figcaption'); caption.textContent=(plot.x_label || plot.xlabel || '横轴：计算模型原始坐标；数值单位见完整数据。')+(logarithmic?' · 对数坐标':''); figure.append(caption); return figure;
}

function renderTree(value, depth=0) {
  const root=document.createElement('div'); root.className='json-tree';
  if (value === null || typeof value !== 'object') { root.textContent=formatNumber(value); return root; }
  const simple=[],nested=[];
  Object.entries(value).forEach(([key,item]) => (item !== null && typeof item === 'object' ? nested : simple).push([key,item]));
  if(simple.length) { const wrap=document.createElement('div'); wrap.className='table-wrap'; wrap.innerHTML=`<table><tbody>${simple.map(([key,item])=>`<tr><td>${escapeHTML(key)}</td><td>${escapeHTML(typeof item==='boolean' ? (item?'是':'否') : formatNumber(item))}</td></tr>`).join('')}</tbody></table>`; root.append(wrap); }
  nested.forEach(([key,item])=>{ const details=document.createElement('details'); details.open=depth<1 && nested.length<5; const summary=document.createElement('summary'); summary.textContent=`${key}${Array.isArray(item)?` (${item.length})`:''}`; details.append(summary); if(depth<5 && (!Array.isArray(item)||item.length<100)) details.append(renderTree(item,depth+1)); else {const pre=document.createElement('pre');pre.className='stdout';pre.textContent=JSON.stringify(item,null,2);details.append(pre);} root.append(details); }); return root;
}

function savedProjects() { return readProjects(); }

function projectDocument(name,request,id=state.projectId) {
  const module=moduleForRequest(state.catalog,request,state.module?.id);
  if(!module)throw new Error('无法识别此请求的工具模块，未保存项目。');
  const previous=savedProjects().find((item)=>item.id===id);
  if(previous&&previous.module!==module.id)id=null;
  return {schema:'power-design-toolkit/mobile-project',schema_version:1,id:id||crypto.randomUUID(),name,module:module.id,saved_at:new Date().toISOString(),request};
}

function openSaveDialog() {
  try {
    const request=currentRequest(); adoptRequestModule(request); state.request=clone(request); syncRequestEditor(); renderForm();
    const existing=savedProjects().find((item)=>item.id===state.projectId);
    $('project-name').value=existing?.name||`${state.module.title} ${new Date().toLocaleDateString('zh-CN')}`;
    $('save-dialog').showModal(); $('project-name').focus();
  } catch(error) { toast(error.message); }
}

function saveProject(event) {
  if(event.submitter?.value!=='save')return;
  event.preventDefault();
  try {
    const name=$('project-name').value.trim(); if(!name){$('project-name').focus();return;}
    const project=projectDocument(name,currentRequest()); const projects=savedProjects(); const index=projects.findIndex((item)=>item.id===project.id);
    if(index>=0)projects[index]=project; else projects.unshift(project);
    writeProjects(projects);state.projectId=project.id;$('save-dialog').close();toast('项目已保存在本机。');
  }catch(error){toast(`保存失败：${error.message}`);}
}

function recoveryButton(label, action) {
  const button=document.createElement('button');button.type='button';button.className='button secondary';button.textContent=label;
  button.addEventListener('click',()=>Promise.resolve().then(action).catch((error)=>toast(error.message)));return button;
}

function renderRecoveryBackups(root) {
  let backups;
  try { backups=listRecoveryBackups(); } catch { return; }
  for (const [index,backup] of backups.entries()) {
    const card=document.createElement('article');card.className='project-card recovery-backup';
    const info=document.createElement('div');info.className='card-info';
    const title=document.createElement('h3');title.textContent='已隔离的原始项目数据';
    const note=document.createElement('p');note.textContent=backup.created_at?new Date(backup.created_at).toLocaleString('zh-CN'):'恢复备份';
    info.append(title,note);card.append(info,recoveryButton('导出恢复备份',()=>exportData(`project-recovery-${index+1}.json`,backup.raw,'application/json')));root.append(card);
  }
}

function renderStorageError(root,error) {
  const notice=document.createElement('section');notice.className='project-card storage-error';notice.setAttribute('role','alert');
  const info=document.createElement('div');info.className='card-info';
  const title=document.createElement('h3');title.textContent='本机项目需要恢复';
  const message=document.createElement('p');message.textContent=error.message;info.append(title,message);notice.append(info);
  if(typeof error.raw==='string') {
    const actions=document.createElement('div');actions.className='card-actions';
    actions.append(recoveryButton('导出原始项目数据',()=>exportData('project-recovery-original.json',error.raw,'application/json')));
    actions.append(recoveryButton('备份并重建列表',()=>{
      if(!window.confirm('将先在本机隔离保留原始项目数据，再建立空项目列表。原始数据仍可在项目页导出。继续吗？'))return;
      quarantineAndReset(error.raw);state.projectId=null;renderProjects();toast('已保留恢复备份并重建列表；请导出备份妥善保存。');
    }));notice.append(actions);
  }
  root.append(notice);renderRecoveryBackups(root);
}

function renderProjects() {
  const root=$('project-list');root.replaceChildren();let projects;
  try { projects=savedProjects(); } catch(error) { renderStorageError(root,error);return; }
  renderRecoveryBackups(root);
  if(!projects.length){const empty=document.createElement('div');empty.className='empty-state';empty.innerHTML='<div class="empty-wave" aria-hidden="true">▤</div><h3>还没有本机项目</h3><p>在计算工作区保存设计，或导入已有项目 JSON。</p>';root.append(empty);return;}
  projects.forEach((project)=>{
    const card=document.createElement('article');card.className='project-card';
    const info=document.createElement('div');info.className='card-info';info.innerHTML=`<h3>${escapeHTML(project.name)}</h3><p>${escapeHTML(project.module)} · ${escapeHTML(new Date(project.saved_at).toLocaleString('zh-CN'))}</p>`;card.append(info);
    const actions=document.createElement('div');actions.className='card-actions';
    [['打开',async()=>{if(!state.ready){toast('请等待计算核心就绪。');return;}const module=state.catalog.modules.find((item)=>item.id===project.module);if(!module){toast('当前版本没有此项目的模块入口。');return;}await openModule(module,project.request,project.id);await runCalculation();}],['导出',()=>exportData(`${safeFilename(project.name)}.json`,JSON.stringify(project,null,2),'application/json')],['删除',()=>{if(window.confirm(`删除本机项目“${project.name}”？导出的文件不会受影响。`)){writeProjects(savedProjects().filter((item)=>item.id!==project.id));renderProjects();}}]].forEach(([label,handler])=>{const button=document.createElement('button');button.className='button secondary';button.textContent=label;button.addEventListener('click',()=>Promise.resolve().then(handler).catch((error)=>toast(error.message)));actions.append(button);});card.append(actions);root.append(card);
  });
}

async function importProject(file) {
  if(!file)return;if(!state.ready)throw new Error('请等待计算核心就绪后导入。');
  savedProjects(); // Refuse imports while the existing list cannot be read safely.
  const text=await file.text();
  const data=JSON.parse(text);assertImportEnvelope(data);
  // Let Python parse the untouched JSON before JavaScript erases 100000.0 vs
  // 100000. Identity metadata travels with the request but is not a form field.
  const prepared=(await call('project.prepare',{text})).result;
  if(!prepared||typeof prepared.action!=='string')throw new Error('项目准备结果缺少有效计算动作。');
  let project;
  if(data.schema==='power-design-toolkit/mobile-project'&&data.schema_version===1&&data.request?.action){
    const module=moduleForRequest(state.catalog,prepared,data.module);if(!module)throw new Error('此项目请求没有已注册的手机工具入口。');
    project={...data,request:prepared,module:module.id,id:crypto.randomUUID(),name:data.name||file.name,saved_at:new Date().toISOString()};
  }
  else if(data.schema==='power-design-toolkit/power-stage-project'||data.inputs?.topology||data.topology){
    const module=state.catalog.modules.find((item)=>item.actions?.includes('powerstage.calculate'));if(!module)throw new Error('当前版本没有功率级入口。');
    project={schema:'power-design-toolkit/mobile-project',schema_version:1,id:crypto.randomUUID(),name:file.name.replace(/\.json$/i,''),module:module.id,saved_at:new Date().toISOString(),request:prepared};
  }else if(typeof data.action==='string'){
    const module=moduleForRequest(state.catalog,prepared);if(!module)throw new Error('无法识别此计算动作对应的工具。');
    project={schema:'power-design-toolkit/mobile-project',schema_version:1,id:crypto.randomUUID(),name:file.name.replace(/\.json$/i,''),module:module.id,saved_at:new Date().toISOString(),request:prepared};
  }else throw new Error('无法识别此 JSON。请选择手机版项目、功率级项目或包含 action 的完整计算请求。');
  writeProjects([project,...savedProjects()]);renderProjects();toast('项目已导入；打开时会重新计算。');
}

function safeFilename(name){return String(name).replace(/[\\/:*?"<>|\u0000-\u001f]/g,'_').slice(0,120)||'export';}
function bytesToBase64(bytes){let text='';for(let start=0;start<bytes.length;start+=16384)text+=String.fromCharCode(...bytes.subarray(start,start+16384));return btoa(text);}
function base64ToBytes(base64){const text=atob(base64);return Uint8Array.from(text,(char)=>char.charCodeAt(0));}

async function exportData(filename,data,mime='application/octet-stream',base64=false){
  filename=safeFilename(filename);
  const bytes=base64?base64ToBytes(data):typeof data==='string'?new TextEncoder().encode(data):data;
  if(Capacitor.isNativePlatform()){
    const path=`exports/${Date.now()}-${filename}`;
    const saved=await Filesystem.writeFile({path,data:bytesToBase64(bytes),directory:Directory.Cache,recursive:true});
    await Share.share({title:filename,files:[saved.uri],dialogTitle:'保存或分享导出文件'});
  }else{
    const url=URL.createObjectURL(new Blob([bytes],{type:mime}));const link=document.createElement('a');link.href=url;link.download=filename;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);
  }
}

async function refreshFiles(){
  const root=$('file-list');
  if(!state.ready){root.innerHTML='<p class="no-results">请等待离线核心就绪后查看文件。</p>';return;}
  const response=await call('files.list');const files=Array.isArray(response.result)?response.result:response.result?.files||response.files||[];
  root.replaceChildren();
  if(!files.length){root.innerHTML='<div class="empty-state"><div class="empty-wave" aria-hidden="true">⇩</div><h3>工作区还没有文件</h3><p>导入数据文件，或使用 CLI 生成报告和 C99 代码。</p></div>';return;}
  files.forEach((file)=>{const path=typeof file==='string'?file:file.path;if(!path)return;const card=document.createElement('article');card.className='file-card';const ext=path.split('.').pop().slice(0,4).toUpperCase();card.innerHTML=`<span class="file-icon" aria-hidden="true">${escapeHTML(ext)}</span><div class="card-info"><h3>${escapeHTML(path)}</h3><p>${typeof file.size==='number'?`${formatNumber(file.size/1024,4)} KB`:'本机工作区'}</p></div>`;const actions=document.createElement('div');actions.className='card-actions';const button=document.createElement('button');button.className='button secondary';button.textContent='导出 / 分享';button.addEventListener('click',()=>exportWorkspaceFile(path).catch((error)=>toast(error.message)));actions.append(button);card.append(actions);root.append(card);});
}

async function exportWorkspaceFile(path){
  const response=await call('files.read',{path,encoding:'base64'});const result=response.result;
  const encoded=typeof result==='string'?result:result?.base64||result?.content||result?.data;
  if(typeof encoded!=='string')throw new Error('文件读取结果缺少数据。');
  await exportData(path.split('/').pop(),encoded,result?.mime||'application/octet-stream',true);
}

async function importDataFiles(files){
  if(!state.ready)throw new Error('请等待离线核心就绪。');
  for(const file of files){const bytes=new Uint8Array(await file.arrayBuffer());await call('files.write',{path:`inputs/${safeFilename(file.name)}`,base64:bytesToBase64(bytes)});}
  await refreshFiles();toast(`已导入 ${files.length} 个数据文件。`);
}

async function exportReport(){
  if(!state.response)return;
  const request=clone(state.completedRequest);
  if(request.action==='powerstage.calculate'){
    const {action,...payload}=request;const path=`exports/power-stage-${Date.now()}.html`;const response=await call('powerstage.report',{...payload,path});
    const generatedPath=response.result?.path||path;
    if(response.files?.some((item)=>item.path===generatedPath)||response.result?.path){await exportWorkspaceFile(generatedPath);return;}
  }
  const title=`${state.module.title} · 离线计算报告`;
  const body=$('result-content').innerHTML;
  const style='body{font:14px system-ui,sans-serif;color:#162e36;max-width:1000px;margin:40px auto;padding:0 20px}h1{font-size:26px}table{border-collapse:collapse;width:100%;margin:12px 0;font-size:12px}td,th{padding:9px;border:1px solid #dde5df;text-align:left}svg{max-width:100%;height:auto}.metric-grid{display:flex;flex-wrap:wrap;gap:14px}.metric{padding:12px;border:1px solid #ddd;min-width:130px}.metric-label{display:block;font-size:12px;color:#66777a}.metric-value{font-size:23px}.metric-unit{margin-left:5px}.result-badge{margin-right:12px;color:#176f67}.chart-card{margin:20px 0;padding:15px;border:1px solid #ddd}.chart-legend{display:flex;gap:15px;font-size:12px}.chart-legend i{display:inline-block;width:15px;height:3px;margin-right:4px}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f5f8f4;padding:14px;font-size:11px}button{display:none}details{margin:12px 0}summary{font-weight:600}.warning{background:#fff7e4;padding:12px}.table-wrap{overflow-x:auto}';
  const doc=`<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${escapeHTML(title)}</title><style>${style}</style><h1>${escapeHTML(title)}</h1><p>生成时间 ${escapeHTML(new Date().toISOString())} · 输入与模型假设见下文。</p>${body}<h2>计算请求</h2><pre>${escapeHTML(JSON.stringify(request,null,2))}</pre></html>`;
  await exportData(`${safeFilename(state.module.id)}-report.html`,doc,'text/html');
}

$('tool-search').addEventListener('input',renderCatalog);
$('licenses').addEventListener('toggle',()=>{if($('licenses').open)loadLicenses();});
$('license-search').addEventListener('input',filterLicenses);
$('license-select').addEventListener('change',showLicense);
$('back-tools').addEventListener('click',()=>{location.hash='tools';});
window.addEventListener('hashchange',route);
['form','json','cli'].forEach((name)=>$(`${name}-tab`).addEventListener('click',()=>setEditor(name)));
$('request-json').addEventListener('input',markEdited);
$('cli-command').addEventListener('change',()=>{updateCliHints();markEdited();});
$('cli-args').addEventListener('input',markEdited);
$('run-calculation').addEventListener('click',runCalculation);
$('cancel-calculation').addEventListener('click',()=>{terminateWorker('计算已由用户停止。');toast('已停止计算，正在恢复离线核心。');startRuntime();});
$('example-select').addEventListener('change',async()=>{const example=state.module?.examples?.find((item)=>item.id===$('example-select').value);if(!example)return;try{markEdited();state.request=clone(example.request||(await call('example',{id:example.id})).result.request);state.schema=example.schema||null;state.projectId=null;syncRequestEditor();renderForm();renderCliCommands();setEditor(state.request.action==='cli'?'cli':'form',false);$('example-select').value=example.id;$('input-error').classList.add('hidden');$('run-progress').textContent='算例已载入，请运行计算。';}catch(error){showInputError(error.message);}});
$('save-project').addEventListener('click',openSaveDialog);
$('save-form').addEventListener('submit',saveProject);
$('import-project').addEventListener('click',()=>$('project-file').click());
$('project-file').addEventListener('change',async(event)=>{try{await importProject(event.target.files[0]);}catch(error){toast(error.message);}event.target.value='';});
$('import-data').addEventListener('click',()=>$('data-file').click());
$('data-file').addEventListener('change',async(event)=>{try{await importDataFiles([...event.target.files]);}catch(error){toast(error.message);}event.target.value='';});
$('refresh-files').addEventListener('click',()=>refreshFiles().catch((error)=>toast(error.message)));
$('export-result').addEventListener('click',()=>{if(state.response)exportData(`${state.module.id}-result.json`,JSON.stringify({request:state.completedRequest,...state.response},null,2),'application/json').catch((error)=>toast(error.message));});
$('export-report').addEventListener('click',()=>exportReport().catch((error)=>toast(error.message)));
route();
startRuntime();
