import test from 'node:test';
import assert from 'node:assert/strict';
import {describeTarget, displayKey, relativeTime, duration, classifierStatus, FRESH_MS} from '../app/display.mjs';
import {emptyMachines, normalizeSnapshot} from '../app/state.mjs';
import {simulationSnapshot} from '../app/simulation.mjs';
import {ROOM, SHELF_ROW, TOWER, MACHINES, UNMONITORED} from '../app/room.mjs';

const now = 1800000000000;
const real = {mode: 'real', configured: true, received: true, apiError: false, now};
const at = ms => new Date(now - ms).toISOString();
const machine = (state, ageMs) => ({id: 'dryer-1', state, observedAt: ageMs === undefined ? null : at(ageMs), source: 'real'});
const facts = d => Object.fromEntries(d.facts);

test('five contract states map to three display states', () => {
  assert.equal(displayKey('running'), 'running');
  assert.equal(displayKey('available'), 'not-running');
  assert.equal(displayKey('complete'), 'not-running');
  assert.equal(displayKey('offline'), 'unknown');
  assert.equal(displayKey('unknown'), 'unknown');
  assert.equal(displayKey(undefined), 'unknown');
  assert.equal(displayKey('fake'), 'unknown');
});

test('fresh real observations show RUNNING / NOT RUNNING with LIVE badge', () => {
  const running = describeTarget(machine('running', 3000), real);
  assert.equal(running.english, 'RUNNING'); assert.equal(running.badge.text, 'LIVE');
  assert.equal(running.trust.key, 'realtime'); assert.equal(facts(running)['마지막 수신'], '방금');
  const idle = describeTarget(machine('available', 6000), real);
  assert.equal(idle.english, 'NOT RUNNING'); assert.equal(idle.label, '작동 중 아님');
  assert.match(idle.message, /빨래가 남아 있을 수/);
  assert.equal(describeTarget(machine('complete', 6000), real).key, 'not-running');
});

test('aging data is flagged DELAYED, expired data is UNKNOWN / signal lost', () => {
  const delayed = describeTarget(machine('running', FRESH_MS + 5000), real);
  assert.equal(delayed.key, 'running'); assert.equal(delayed.badge.text, 'DELAYED');
  assert.match(delayed.trust.label, /15초째/);
  // Even if a caller forgets expireMachines(), the display never confirms stale data.
  const stale = describeTarget(machine('running', 31000), real);
  assert.equal(stale.key, 'unknown'); assert.equal(stale.reason, 'signal-lost'); assert.equal(stale.badge.text, 'SIGNAL LOST');
  const offline = describeTarget(machine('offline', 40000), real);
  assert.equal(offline.reason, 'signal-lost'); assert.equal(facts(offline)['센서 연결'], '끊김');
  assert.equal(facts(offline)['마지막 수신'], '40초 전');
});

test('UNKNOWN always explains why', () => {
  const reason = (m, ctx) => describeTarget(m, {...real, ...ctx}).reason;
  assert.equal(reason(emptyMachines()[0], {configured: false, received: false}), 'unconfigured');
  assert.equal(reason(emptyMachines()[0], {received: false}), 'connecting');
  assert.equal(reason(emptyMachines()[0], {apiError: true}), 'api-error');
  assert.equal(reason(emptyMachines()[0], {}), 'no-data');
  assert.equal(reason(machine('unknown', 2000), {}), 'undetermined');
  const unconfigured = describeTarget(emptyMachines()[0], {...real, configured: false, received: false});
  assert.equal(unconfigured.badge.text, 'NOT CONNECTED'); assert.equal(facts(unconfigured)['마지막 수신'], '수신 기록 없음');
  assert.equal(facts(unconfigured)['표시 상태'], '판단 보류');
});

test('API errors keep a still-fresh reading but mark it delayed', () => {
  const d = describeTarget(machine('running', 2000), {...real, apiError: true});
  assert.equal(d.key, 'running'); assert.equal(d.trust.key, 'delayed'); assert.equal(d.badge.text, 'DELAYED');
});

test('state change time: absent is "not provided", invalid is "unknown", never estimated', () => {
  // changedAt is one instant (current state since), so the rows are never called start/end.
  for (const state of ['running', 'available', 'complete']) {
    const d = describeTarget(machine(state, 2000), real);
    assert.equal(facts(d)['상태 변경 시각'], '서버 미제공'); assert.equal(facts(d)['현재 상태 경과'], '서버 미제공');
    assert.ok(!d.facts.some(([label]) => /작동 시작|작동 종료|종료 후/.test(label)));
  }
  const ok = describeTarget({...machine('running', 2000), changedAt: at(23 * 60000)}, real);
  assert.equal(facts(ok)['현재 상태 경과'], '약 23분');
  assert.match(facts(ok)['상태 변경 시각'], /\d{1,2}:\d{2}/);
  const offset = describeTarget({...machine('available', 2000), changedAt: new Date(now - 5 * 60000).toISOString().replace('Z', '+00:00')}, real);
  assert.equal(facts(offset)['현재 상태 경과'], '약 5분');
  const invalid = [
    new Date(now + 60000).toISOString(),        // future
    at(1000),                                   // later than observedAt (2 s ago)
    '2026-12-01T14:20:11',                      // no time zone
    'yesterday', 12345, {},
  ];
  for (const changedAt of invalid) {
    const d = describeTarget({...machine('running', 2000), changedAt}, real);
    assert.equal(d.key, 'running', String(changedAt));
    assert.equal(facts(d)['상태 변경 시각'], '확인 불가', String(changedAt));
    assert.equal(facts(d)['현재 상태 경과'], '확인 불가', String(changedAt));
  }
});

test('expired data hides change time and never treats expiry as an end', () => {
  const d = describeTarget({...machine('running', 45000), changedAt: at(20 * 60000)}, real);
  assert.equal(d.key, 'unknown'); assert.equal(d.reason, 'signal-lost');
  assert.ok(!('상태 변경 시각' in facts(d)));
  assert.ok(!/종료|NOT RUNNING/.test(JSON.stringify(d.facts) + d.message + d.english));
});

test('classifier: not provided, unvalidated, validated and malformed are distinct', () => {
  const status = classifier => describeTarget({...machine('running', 2000), classifier}, real).classifier;
  assert.equal(describeTarget(machine('running', 2000), real).classifier, 'absent');
  assert.equal(status({id: 'x'}), 'absent');
  assert.equal(status({id: 'x', validated: false}), 'unvalidated');
  assert.equal(status({id: 'x', validated: true}), 'validated');
  for (const bad of ['yes', 1, [], {id: 5, validated: true}, {id: 'x', validated: 'true'}, {id: 'x'.repeat(65), validated: false}, {id: 'x', validated: true, validationRef: 7}]) {
    assert.equal(status(bad), 'invalid', JSON.stringify(bad));
  }
  assert.equal(classifierStatus(null), 'absent');
  assert.equal(describeTarget(simulationSnapshot('busy')[0], {mode: 'simulation', now}).classifier, 'simulation');
});

test('offline / unknown never show change time or elapsed time, even if the server sends changedAt', () => {
  for (const state of ['offline', 'unknown']) {
    const d = describeTarget({...machine(state, 2000), changedAt: at(60000)}, real);
    assert.equal(d.key, 'unknown');
    assert.ok(!d.facts.some(([label]) => /상태 변경 시각|현재 상태 경과/.test(label)), state);
  }
});

test('simulation is always labelled virtual', () => {
  for (const scenario of ['busy', 'available', 'offline', 'cycle', 'mixed']) {
    const target = simulationSnapshot(scenario, 0)[0];
    const d = describeTarget(target, {mode: 'simulation', now, virtualChangedAt: now - 90000});
    assert.equal(d.badge.text, 'SIMULATION'); assert.equal(d.trust.key, 'virtual'); assert.equal(d.source, '시뮬레이션');
    assert.equal(facts(d)['마지막 수신'], '가상 데이터');
    for (const [, value] of d.facts.slice(1, 3)) assert.match(value, /가상|판단 보류/);
  }
  assert.equal(describeTarget(simulationSnapshot('busy')[0], {mode: 'simulation', now}).key, 'running');
  assert.equal(describeTarget(simulationSnapshot('available')[0], {mode: 'simulation', now}).key, 'not-running');
  assert.equal(describeTarget(simulationSnapshot('offline')[0], {mode: 'simulation', now}).reason, 'signal-lost');
});

test('no output ever claims the dryer is available or free', () => {
  const contexts = [real, {...real, apiError: true}, {...real, configured: false, received: false}, {...real, received: false}, {mode: 'simulation', now, virtualChangedAt: now}];
  const machines = ['running', 'available', 'complete', 'offline', 'unknown'].flatMap(s => [machine(s), machine(s, 1000), machine(s, 20000), machine(s, 60000)]);
  for (const ctx of contexts) for (const m of machines) {
    const d = describeTarget(m, ctx);
    // Only user-visible strings (internal keys such as "unavailable" are not shown).
    const text = [d.label, d.english, d.message, d.source, d.trust.label, d.badge.text, d.badge.label, ...d.facts.flat()].join(' | ');
    assert.ok(!/사용 가능|비어 있|빈 건조기|이용 가능|\bAVAILABLE\b|\bFREE\b/i.test(text), text);
  }
});

test('relative time and duration formatting', () => {
  assert.equal(relativeTime(null), null); assert.equal(relativeTime(-5000), '방금');
  assert.equal(relativeTime(8000), '8초 전'); assert.equal(relativeTime(180000), '3분 전'); assert.equal(relativeTime(7200000), '2시간 전');
  assert.equal(duration(45000), '45초'); assert.equal(duration(23 * 60000), '23분'); assert.equal(duration(95 * 60000), '1시간 35분');
});

test('room layout: four machines under the shelf, a two-tier tower, only the dryer next to the tower is monitored', () => {
  assert.equal(ROOM.name, '기숙사 5층 세탁실'); assert.equal(ROOM.floor, '5F'); assert.equal(ROOM.targetName, '2단 타워 옆 건조기');
  assert.equal(SHELF_ROW.length, 4); assert.equal(TOWER.length, 2); assert.equal(MACHINES.length, 6);
  assert.equal(MACHINES.filter(m => m.monitored).length, 1); assert.equal(UNMONITORED.length, 5);
  // Rightmost under the shelf = immediately left of the tower.
  assert.equal(SHELF_ROW.at(-1).id, ROOM.targetId); assert.ok(SHELF_ROW.at(-1).monitored);
  assert.ok(UNMONITORED.every(m => m.id === null));
  // The target ID must be one the existing data contract accepts.
  const result = normalizeSnapshot({schema: 1, source: 'real', machines: [{id: ROOM.targetId, state: 'running', observedAt: at(0)}]}, now);
  assert.equal(result.find(m => m.id === ROOM.targetId).state, 'running');
});
