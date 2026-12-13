import test from 'node:test';
import assert from 'node:assert/strict';
import { PROJECT_STORAGE_KEY as KEY, RECOVERY_PREFIX, ProjectStorageError, readProjects, writeProjects,
  listRecoveryBackups, quarantineAndReset, assertImportEnvelope } from '../src/project-store.js';

const project = (id='first') => ({schema:'power-design-toolkit/mobile-project',schema_version:1,id,name:'旧项目',
  module:'powerstage',saved_at:'2026-12-03T12:00:00Z',request:{action:'powerstage.calculate',inputs:{topology:'T01',fsw_hz:100000},_mobile_numeric_types:{'inputs.fsw_hz':'float'}}});
function memory(raw=null) {
  const data=new Map(raw===null?[]:[[KEY,raw]]),writes=[];
  return {data,writes,fail:null,get length(){return data.size;},key(index){return [...data.keys()][index]??null;},
    getItem(key){return data.get(key)??null;},setItem(key,value){if(this.fail?.(key))throw new Error('QuotaExceededError');writes.push([key,value]);data.set(key,value);}};
}

test('normal old list and numeric transport metadata survive save/read',()=>{
  const initial=project(),storage=memory(JSON.stringify([initial]));
  assert.deepEqual(readProjects(storage),[initial]);
  writeProjects([project('second'),initial],storage);
  assert.deepEqual(readProjects(storage),[project('second'),initial]);
});
for(const [name,raw] of [
  ['invalid JSON','{broken'],['valid future envelope',JSON.stringify({schema_version:2,projects:[project()]})],
  ['empty string',''],['null record','[null]'],['missing identity',JSON.stringify([{request:{action:'catalog'}}])],
  ['duplicate IDs',JSON.stringify([project(),project()])],['future record version',JSON.stringify([{...project(),schema_version:2}])],
])test(`${name}: read and write refuse without losing any original bytes`,()=>{
  const storage=memory(raw);
  assert.throws(()=>readProjects(storage),error=>error instanceof ProjectStorageError&&error.raw===raw);
  assert.throws(()=>writeProjects([project('new')],storage),ProjectStorageError);
  assert.equal(storage.getItem(KEY),raw);assert.deepEqual(storage.writes,[]);
});

test('new invalid record never damages a readable project list',()=>{
  const raw=JSON.stringify([project()]),storage=memory(raw);
  assert.throws(()=>writeProjects([null],storage));assert.equal(storage.getItem(KEY),raw);assert.equal(storage.writes.length,0);
});
test('quota failure preserves readable existing data',()=>{
  const raw=JSON.stringify([project()]),storage=memory(raw);storage.fail=()=>true;
  assert.throws(()=>writeProjects([project('new')],storage),/存储空间不足/);assert.equal(storage.getItem(KEY),raw);
});
test('storage permission failure is distinct from empty storage',()=>{
  const storage=memory();storage.getItem=()=>{throw new Error('SecurityError');};
  assert.throws(()=>readProjects(storage),/无法访问/);assert.throws(()=>writeProjects([],storage));assert.equal(storage.writes.length,0);
});
test('explicit recovery preserves exact raw data before creating an empty list',()=>{
  const raw='{broken 中文',storage=memory(raw),key=quarantineAndReset(raw,storage);
  assert(key.startsWith(RECOVERY_PREFIX));assert.deepEqual(readProjects(storage),[]);
  assert.equal(JSON.parse(storage.getItem(key)).raw,raw);
  assert.equal(storage.writes[0][0],key);assert.equal(storage.writes[1][0],KEY);
  const backups=listRecoveryBackups(storage);assert.equal(backups.length,1);assert.equal(backups[0].raw,raw);
  writeProjects([project()],storage);assert.equal(listRecoveryBackups(storage)[0].raw,raw);
});
test('failed backup cannot reset original data',()=>{
  const raw='{broken',storage=memory(raw);storage.fail=key=>key.startsWith(RECOVERY_PREFIX);
  assert.throws(()=>quarantineAndReset(raw,storage),/未能完成备份/);assert.equal(storage.getItem(KEY),raw);assert.equal(storage.writes.length,0);
});
test('failed reset retains both original and recovery backup',()=>{
  const raw='{broken',storage=memory(raw);storage.fail=key=>key===KEY;
  assert.throws(()=>quarantineAndReset(raw,storage),/未能完成备份/);assert.equal(storage.getItem(KEY),raw);assert.equal(listRecoveryBackups(storage)[0].raw,raw);
});
test('stale recovery screen cannot clear a newly valid list',()=>{
  const storage=memory(JSON.stringify([project()]));
  assert.throws(()=>quarantineAndReset('{old-corrupt',storage),/已变化/);
  assert.throws(()=>quarantineAndReset(storage.getItem(KEY),storage),/当前项目列表正常/);
  assert.deepEqual(readProjects(storage),[project()]);assert.equal(storage.writes.length,0);
});
test('recognized envelopes cannot fall through into bare actions',()=>{
  for(const schema_version of [undefined,null,false,true,0,2,'1'])
    assert.throws(()=>assertImportEnvelope({schema:'power-design-toolkit/mobile-project',schema_version,request:{action:'catalog'},action:'catalog',inputs:{topology:'T01'}}));
  for(const schema of [null,'','future/project',false])assert.throws(()=>assertImportEnvelope({schema,action:'catalog'}));
  assert.doesNotThrow(()=>assertImportEnvelope(project()));
  assert.doesNotThrow(()=>assertImportEnvelope({schema:'power-design-toolkit/power-stage-project',inputs:{topology:'T01'}}));
  assert.doesNotThrow(()=>assertImportEnvelope({action:'catalog'}));assert.doesNotThrow(()=>assertImportEnvelope({topology:'T01'}));
});
