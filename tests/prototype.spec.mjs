import {test, expect} from '@playwright/test';

test('configured API without sensor data is connected-and-waiting, not API unconfigured', async ({page}) => {
  await page.route('**/viewer.mjs*',route=>route.abort());
  await page.route('**/app-config.json',route=>route.fulfill({json:{schema:1,snapshotUrl:'https://prototype.example/api/status'}}));
  await page.route('https://prototype.example/api/status',route=>route.fulfill({headers:{'Access-Control-Allow-Origin':'*'},json:{schema:1,source:'real',machines:[]}}));
  await page.goto('/');
  await expect(page.locator('#sourceBadgeText')).toHaveText('SENSOR WAIT');
  await expect(page.locator('#facts')).toContainText('API 연결됨 · 센서 대기');
  await expect(page.locator('#stateLabel')).toHaveText('확인 불가');
  await expect(page.locator('body')).not.toContainText('가장 왼쪽 건조기');
});

test('prototype API states keep the normal UI without validation banners; stale data still fails closed', async ({page}) => {
  let state = 'running', stale = false;
  const writes = [];
  page.on('request', request => { if (request.method() !== 'GET') writes.push(request.url()); });
  await page.route('**/viewer.mjs*', route => route.abort());
  await page.route('https://fonts.googleapis.com/**', route => route.abort());
  await page.route('**/app-config.json', route => route.fulfill({json:{schema:1,snapshotUrl:'https://prototype.example/api/status'}}));
  await page.route('https://prototype.example/api/status', route => route.fulfill({
    headers:{'Access-Control-Allow-Origin':'*'},
    json:{schema:1,source:'real',machines:[{id:'dryer-1',state,
      observedAt:new Date(Date.now() - (stale ? 60000 : 0)).toISOString(),
      classifier:{id:'rms-hysteresis-prototype-v1',validated:false}}]},
  }));
  await page.goto('/');
  await expect(page.locator('#stateLabel')).toHaveText('작동 중');
  await expect(page.locator('body')).not.toContainText(/검증 전|실험용/);
  state = 'available';
  await page.reload();
  await expect(page.locator('#stateLabel')).toHaveText('작동 중 아님');
  await expect(page.locator('body')).not.toContainText(/검증 전|실험용/);
  stale = true;
  await page.reload();
  await expect(page.locator('#stateLabel')).toHaveText('확인 불가');
  await expect(page.locator('#sourceBadgeText')).toHaveText('SIGNAL LOST');
  expect(writes).toEqual([]);
});
