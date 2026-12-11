import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync, readdirSync} from 'node:fs';
import {execFileSync} from 'node:child_process';
import {emptyMachines, normalizeSnapshot, expireMachines, safeSnapshotURL, availableCount} from '../app/state.mjs';
import {simulationSnapshot} from '../app/simulation.mjs';
import {RealSource} from '../app/real-source.mjs';
const now=1800000000000;
const snapshot=(state='running', observedAt=new Date(now).toISOString())=>({schema:1,source:'real',machines:[{id:'dryer-1',state,observedAt}]});

test('lab remains byte-identical to the original entire index; modules/asset unchanged',()=>{
  const baseline=path=>execFileSync('git',['show','7c5e922:'+path],{maxBuffer:20*1024*1024});
  assert.deepEqual(readFileSync(new URL('../lab.html',import.meta.url)),baseline('index.html'));
  for(const file of ['led-remote.mjs','controller.html','dryer.glb','test-led.mjs']) assert.deepEqual(readFileSync(new URL('../'+file,import.meta.url)),baseline(file));
});
test('real mode starts unknown; no invented availability',()=>{
  assert.equal(availableCount(emptyMachines()),0);
  assert.ok(emptyMachines().every(m=>m.state==='unknown'&&m.source==='real'&&m.observedAt===null));
});
test('only recognized real schema; timestamps, duplicates and IDs validated',()=>{
  const result=normalizeSnapshot(snapshot(),now);
  assert.equal(result[0].state,'running');assert.equal(result[1].state,'unknown');
  for(const input of [null,{...snapshot(),source:'simulation'},{...snapshot(),schema:2},
    snapshot('fake'),snapshot('running','bad'),snapshot('running',new Date(now+6000).toISOString()),
    {...snapshot(),machines:[...snapshot().machines,...snapshot().machines]},
    {...snapshot(),machines:[{id:'other',state:'running',observedAt:new Date(now).toISOString()}]}]){
    assert.throws(()=>normalizeSnapshot(input,now));
  }
});
test('stale real availability becomes offline, never silently simulated',()=>{
  const result=normalizeSnapshot(snapshot('available',new Date(now-31000).toISOString()),now);
  assert.equal(result[0].state,'offline');assert.equal(availableCount(result),0);
  assert.equal(expireMachines(normalizeSnapshot(snapshot('running'),now),now+31000)[0].state,'offline');
});
test('simulation isolated, explicit source, no real timestamps',()=>{
  for(const scenario of ['mixed','busy','available','offline','cycle']){
    const result=simulationSnapshot(scenario,15);
    assert.equal(result.length,3);assert.ok(result.every(m=>m.source==='simulation'&&m.observedAt===null));
  }
  assert.equal(simulationSnapshot('cycle',0)[0].state,'running');
  assert.equal(simulationSnapshot('cycle',13)[0].state,'complete');
  assert.throws(()=>simulationSnapshot('bad'));
});
test('public endpoint must use HTTPS with no credentials, query or hash',()=>{
  assert.equal(safeSnapshotURL(null),null);
  assert.equal(safeSnapshotURL('https://status.example/api/status'),'https://status.example/api/status');
  for(const url of ['http://example.com','https://u:p@example.com','https://example.com?token=abc','https://example.com/#password']) assert.throws(()=>safeSnapshotURL(url));
});
test('real source performs GET only, omits browser credentials, rejects demo response',async()=>{
  let options;
  const source=new RealSource('https://status.example/api/status',{now:()=>now,fetcher:async(url,o)=>{options=o;return {ok:true,text:async()=>JSON.stringify(snapshot())};}});
  const result=await source.read();assert.equal(result[0].state,'running');
  assert.equal(options.method,'GET');assert.equal(options.credentials,'omit');assert.equal(options.redirect,'error');
  assert.equal('headers' in options,false);
  source.fetcher=async()=>({ok:true,text:async()=>JSON.stringify({...snapshot(),source:'simulation'})});
  await assert.rejects(()=>source.read());
});
test('real source fails closed for unconfigured, bad status, oversize and invalid JSON',async()=>{
  let calls=0;
  const empty=new RealSource(null,{fetcher:async()=>{calls++;}});
  await assert.rejects(()=>empty.read());assert.equal(calls,0);
  for(const response of [{ok:false},{ok:true,text:async()=>'{bad'}, {ok:true,text:async()=>'x'.repeat(65537)}]){
    await assert.rejects(()=>new RealSource('https://status.example/api/status',{fetcher:async()=>response}).read());
  }
});
test('public application has no MQTT client, account or publish functions',()=>{
  const index=readFileSync(new URL('../index.html',import.meta.url),'utf8');
  assert.ok(index.includes('DormDry'));assert.ok(index.includes('./lab.html'));
  assert.ok(!index.includes('mqtt.min.js'));assert.ok(!index.includes('cloudPass'));assert.ok(!index.includes('tkfk_mqtt'));
  for(const file of readdirSync(new URL('../app',import.meta.url))){
    const text=readFileSync(new URL('../app/'+file,import.meta.url),'utf8');
    assert.ok(!text.includes('.publish('),file);assert.ok(!text.includes('mqtt.connect('),file);assert.ok(!text.includes('led-remote'),file);
  }
  const config=JSON.parse(readFileSync(new URL('../app-config.json',import.meta.url)));
  assert.deepEqual(Object.keys(config).sort(),['schema','snapshotUrl']);
  assert.equal(config.schema,1);
  assert.equal(safeSnapshotURL(config.snapshotUrl),config.snapshotUrl);
});
