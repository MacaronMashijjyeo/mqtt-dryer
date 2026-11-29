export const MACHINE_IDS = ['dryer-1', 'dryer-2', 'dryer-3'];
export const STATE_LABELS = Object.freeze({available:'사용 가능', running:'사용 중', complete:'건조 완료', offline:'연결 끊김', unknown:'확인 필요'});
const STATES = new Set(Object.keys(STATE_LABELS));
export const STALE_MS = 30000;
export function emptyMachines() {
  return MACHINE_IDS.map((id, i) => ({id, name:`건조기 ${i + 1}`, state:'unknown', observedAt:null, source:'real'}));
}
export function normalizeSnapshot(value, now = Date.now()) {
  if (!value || value.source !== 'real' || value.schema !== 1 || !Array.isArray(value.machines) || value.machines.length > 20) {
    throw new TypeError('실제 데이터 응답 형식이 올바르지 않습니다.');
  }
  const seen = new Set();
  const input = new Map();
  for (const item of value.machines) {
    if (!item || !MACHINE_IDS.includes(item.id) || seen.has(item.id) || !STATES.has(item.state)) throw new TypeError('잘못된 장비 상태');
    const time = typeof item.observedAt === 'string' ? Date.parse(item.observedAt) : NaN;
    if (!Number.isFinite(time) || time > now + 5000) throw new TypeError('잘못된 관측 시각');
    seen.add(item.id);
    input.set(item.id, {id:item.id, state:item.state, observedAt:new Date(time).toISOString()});
  }
  return emptyMachines().map(base => {
    const item = input.get(base.id);
    return item ? {...base, ...item, state:now - Date.parse(item.observedAt) > STALE_MS ? 'offline' : item.state} : base;
  });
}
export function expireMachines(machines, now = Date.now()) {
  return machines.map(m => m.source === 'real' && m.observedAt && now - Date.parse(m.observedAt) > STALE_MS ? {...m, state:'offline'} : m);
}
export function availableCount(machines) { return machines.filter(m => m.state === 'available').length; }
export function safeSnapshotURL(url, base = globalThis.location?.href || 'https://example.invalid/') {
  if (url === null || url === undefined || url === '') return null;
  if (typeof url !== 'string') throw new TypeError('API 주소 형식 오류');
  const parsed = new URL(url, base);
  if (parsed.protocol !== 'https:' || parsed.username || parsed.password || parsed.search || parsed.hash) throw new TypeError('인증정보·쿼리 없는 HTTPS API 주소가 필요합니다.');
  return parsed.href;
}
