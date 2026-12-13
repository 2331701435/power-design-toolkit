/** Local project storage: unreadable data is never treated as an empty list. */
export const PROJECT_STORAGE_KEY = 'power-design-mobile-projects-v1';
export const RECOVERY_PREFIX = `${PROJECT_STORAGE_KEY}-recovery:`;
const MOBILE_SCHEMA = 'power-design-toolkit/mobile-project';
const STAGE_SCHEMA = 'power-design-toolkit/power-stage-project';
const record = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);
const text = (value) => typeof value === 'string' && value.trim().length > 0;

export class ProjectStorageError extends Error {
  constructor(message, raw = null) { super(message); this.name = 'ProjectStorageError'; this.raw = raw; }
}

export function assertImportEnvelope(document) {
  if (!record(document)) throw new Error('项目文件必须是 JSON 对象。');
  if (!Object.hasOwn(document, 'schema')) return;
  if (document.schema === MOBILE_SCHEMA) {
    if (document.schema_version !== 1) throw new Error('不支持此手机版项目版本；未导入或修改本机项目。');
    if (!record(document.request) || !text(document.request.action)) throw new Error('手机版项目缺少有效计算请求。');
  } else if (document.schema !== STAGE_SCHEMA) {
    throw new Error('无法识别项目 schema；未按普通计算请求导入。');
  }
}

function validateProjects(projects) {
  if (!Array.isArray(projects)) throw new Error('项目数据不是有效的项目列表。');
  const identifiers = new Set();
  for (const item of projects) {
    if (!record(item) || item.schema !== MOBILE_SCHEMA || item.schema_version !== 1
      || !['id', 'name', 'module', 'saved_at'].every((key) => text(item[key]))
      || !record(item.request) || !text(item.request.action)) {
      throw new Error('项目列表包含损坏或不支持的记录。');
    }
    if (identifiers.has(item.id)) throw new Error('项目列表包含重复标识，不能安全修改。');
    identifiers.add(item.id);
  }
  return projects;
}

function rawProjects(storage) {
  try { return storage.getItem(PROJECT_STORAGE_KEY); }
  catch { throw new ProjectStorageError('无法访问本机项目存储；原有项目未修改。'); }
}

export function readProjects(storage = localStorage) {
  const raw = rawProjects(storage);
  if (raw === null) return [];
  try { return validateProjects(JSON.parse(raw)); }
  catch (error) { throw new ProjectStorageError(`${error.message} 原始数据已保留，请先导出恢复备份。`, raw); }
}

export function writeProjects(projects, storage = localStorage) {
  // Check the existing list as well as the new document before touching storage.
  readProjects(storage);
  validateProjects(projects);
  let serialized;
  try { serialized = JSON.stringify(projects); }
  catch { throw new ProjectStorageError('项目无法序列化；原有项目未修改。'); }
  try { storage.setItem(PROJECT_STORAGE_KEY, serialized); }
  catch { throw new ProjectStorageError('保存失败：存储空间不足或不可用；原有项目未修改。'); }
}

export function listRecoveryBackups(storage = localStorage) {
  const backups = [];
  for (let index = 0; index < storage.length; index++) {
    const key = storage.key(index);
    if (!key?.startsWith(RECOVERY_PREFIX)) continue;
    const text = storage.getItem(key);
    if (text === null) continue;
    try {
      const data = JSON.parse(text);
      if (data.schema === 'power-design-toolkit/mobile-project-recovery' && typeof data.raw === 'string') {
        backups.push({ key, raw: data.raw, created_at: data.created_at });
      } else { backups.push({ key, raw: text, created_at: null }); }
    } catch { backups.push({ key, raw: text, created_at: null }); }
  }
  return backups.sort((a, b) => b.key.localeCompare(a.key));
}

export function quarantineAndReset(expectedRaw, storage = localStorage) {
  if (typeof expectedRaw !== 'string' || rawProjects(storage) !== expectedRaw) {
    throw new ProjectStorageError('项目数据已变化，请重新打开项目页再恢复。');
  }
  try { readProjects(storage); }
  catch (error) {
    if (!(error instanceof ProjectStorageError) || error.raw !== expectedRaw) throw error;
    const created_at = new Date().toISOString();
    const key = `${RECOVERY_PREFIX}${created_at}:${crypto.randomUUID()}`;
    const backup = JSON.stringify({ schema: 'power-design-toolkit/mobile-project-recovery', schema_version: 1, created_at, raw: expectedRaw });
    try {
      storage.setItem(key, backup);
      if (storage.getItem(key) !== backup) throw new Error('Backup readback failed');
      if (rawProjects(storage) !== expectedRaw) throw new Error('Project data changed');
      storage.setItem(PROJECT_STORAGE_KEY, '[]');
    } catch {
      throw new ProjectStorageError('未能完成备份并重建；原始项目数据仍保留。请先导出原始数据，检查存储空间后重试。', expectedRaw);
    }
    return key;
  }
  throw new ProjectStorageError('当前项目列表正常，未重建或删除项目。');
}
