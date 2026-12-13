import {test,expect} from '@playwright/test';

test('live undecided data says checking, actual missing signal says no signal, and app assets share one version',async({page})=>{
  let state='unknown';const urls=[];const errors=[];
  page.on('request',r=>{if(new URL(r.url()).pathname.includes('/app/')&&new URL(r.url()).pathname.endsWith('.mjs'))urls.push(r.url());});
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/viewer.mjs*',r=>r.abort());
  await page.route('https://cdn.jsdelivr.net/gh/orioncactus/**',r=>r.abort());
  await page.route('**/app-config.json',r=>r.fulfill({json:{schema:1,snapshotUrl:'https://status.example/api/status'}}));
  await page.route('https://status.example/api/status',r=>r.fulfill({headers:{'Access-Control-Allow-Origin':'*'},json:{schema:1,source:'real',machines:[{id:'dryer-1',state,observedAt:new Date().toISOString()}]}}));
  await page.goto('/');
  await expect(page.locator('#sourceBadgeText')).toHaveText('LIVE');
  await expect(page.locator('#stateDisplay')).toHaveText(/Checking\s*status\./);
  await expect(page.locator('#stateDisplay')).not.toContainText('signal');
  expect(urls.length).toBeGreaterThanOrEqual(6);
  expect(urls.every(url=>new URL(url).searchParams.get('v')==='20261213-status1')).toBe(true);
  expect(errors).toEqual([]);
  state='offline';await page.reload();
  await expect(page.locator('#sourceBadgeText')).toHaveText('SIGNAL LOST');
  await expect(page.locator('#stateDisplay')).toHaveText(/No\s*signal\./);
  state='running';await page.reload();
  await expect(page.locator('#stateLabel')).toHaveText('작동 중');
  await expect(page.locator('#stateDisplay')).toHaveText(/In\s*motion\./);
});
