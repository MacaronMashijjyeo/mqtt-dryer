import {normalizeSnapshot, safeSnapshotURL} from './state.mjs?v=20261213-status1';
// Public browser code has no MQTT client, account, token or publish capability.
export class RealSource {
  constructor(endpoint, {fetcher = globalThis.fetch.bind(globalThis), now = () => Date.now()} = {}) {
    this.endpoint = safeSnapshotURL(endpoint);
    this.fetcher = fetcher;
    this.now = now;
    this.controller = null;
  }
  stop() { this.controller?.abort(); this.controller = null; }
  async read() {
    if (!this.endpoint) throw new Error('실제 데이터 API가 아직 연결되지 않았습니다.');
    this.stop();
    const controller = new AbortController(); this.controller = controller;
    const timer = setTimeout(() => controller.abort(), 7000);
    try {
      const response = await this.fetcher(this.endpoint, {method:'GET', credentials:'omit', cache:'no-store', redirect:'error', signal:controller.signal});
      if (!response.ok) throw new Error('실제 데이터 서버에 연결할 수 없습니다.');
      const text = await response.text();
      if (text.length > 65536) throw new Error('데이터 응답이 너무 큽니다.');
      return normalizeSnapshot(JSON.parse(text), this.now());
    } finally { clearTimeout(timer); if (this.controller === controller) this.controller = null; }
  }
}
