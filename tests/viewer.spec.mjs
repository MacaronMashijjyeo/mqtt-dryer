import {test, expect} from '@playwright/test';
import {readFile} from 'node:fs/promises';

// Serve the same pinned Three.js version locally for a network-independent
// graphics test. Unlike the lab regression, this uses real Three.js/WebGL.
async function localThree(page) {
  await page.route('**/app-config.json',route=>route.fulfill({json:{schema:1,snapshotUrl:null}}));
  await page.route('https://cdn.jsdelivr.net/npm/three@0.180.0/**',async route=>{
    const suffix=new URL(route.request().url()).pathname.split('/three@0.180.0/')[1];
    const body=await readFile(new URL('../node_modules/three/'+suffix,import.meta.url));
    await route.fulfill({contentType:'text/javascript',headers:{'Access-Control-Allow-Origin':'*'},body});
  });
  await page.route('https://fonts.googleapis.com/**',route=>route.abort());
  await page.route('https://cdn.jsdelivr.net/gh/orioncactus/**',route=>route.abort());
}

test('3D laundry room: lazy-loaded shared dryer.glb, 4 dryers on 4 washers, target follows state; no WebSocket',async({page})=>{
  test.setTimeout(60000);
  await localThree(page);
  let glbRequests=0;const sockets=[];
  page.on('request',request=>{if(request.url().endsWith('/dryer.glb'))glbRequests++;});
  page.on('websocket',socket=>sockets.push(socket.url()));
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  await page.goto('/');
  // Status first: the 13 MB model is not fetched until the panel nears the viewport.
  await expect(page.locator('#stateLabel')).toHaveText('확인 불가');
  await page.waitForTimeout(500);
  expect(glbRequests).toBe(0);
  await page.locator('#viewer').scrollIntoViewIfNeeded();
  await expect(page.locator('#viewer')).toHaveAttribute('data-scene','ready',{timeout:30000});
  await expect(page.locator('#viewer canvas')).toBeVisible();
  await expect(page.locator('#modelFallback')).toBeHidden();
  await expect(page.locator('#viewer')).toHaveAttribute('data-dryers','4');
  await expect(page.locator('#viewer')).toHaveAttribute('data-washers','4');
  await expect(page.locator('#viewer')).toHaveAttribute('data-target-state','unknown');
  const tag=page.locator('#viewer .twin-tag');
  await expect(tag).toHaveText('대상 건조기');
  const [tagBox,viewBox]=[await tag.boundingBox(),await page.locator('#viewer').boundingBox()];
  expect(tagBox.x).toBeGreaterThanOrEqual(viewBox.x);
  expect(tagBox.y).toBeGreaterThanOrEqual(viewBox.y);
  expect(tagBox.x+tagBox.width).toBeLessThanOrEqual(viewBox.x+viewBox.width/2);
  await expect(page.locator('#viewer')).toHaveAttribute('data-running','false');

  await page.locator('#demoMode').click();
  await page.locator('#scenario').selectOption('busy');
  await expect(page.locator('#viewer')).toHaveAttribute('data-running','true');
  await expect(page.locator('#viewer')).toHaveAttribute('data-target-state','running');
  await expect(page.locator('#twinState')).toHaveText('작동 중');
  await page.locator('#scenario').selectOption('available');
  await expect(page.locator('#viewer')).toHaveAttribute('data-target-state','not-running');
  await page.locator('#viewer').scrollIntoViewIfNeeded();
  await page.waitForTimeout(300);
  await page.screenshot({path:'test-results/dormdry-mobile-3d-simulation.png',fullPage:true});
  await page.locator('#exitDemo').click();
  await expect(page.locator('#viewer')).toHaveAttribute('data-target-state','unknown');
  expect(glbRequests).toBe(1);expect(sockets).toEqual([]);expect(errors).toEqual([]);
  expect(await page.locator('#viewer canvas').evaluate(canvas=>canvas.width>0&&canvas.height>0)).toBe(true);
});

test('data-saver mode waits for an explicit tap before downloading the 3D room',async({page})=>{
  test.setTimeout(60000);
  await page.addInitScript(()=>Object.defineProperty(navigator,'connection',{configurable:true,value:{saveData:true}}));
  await localThree(page);
  let glbRequests=0;page.on('request',request=>{if(request.url().endsWith('/dryer.glb'))glbRequests++;});
  await page.goto('/');
  await page.locator('#viewer').scrollIntoViewIfNeeded();
  await expect(page.locator('#load3d')).toBeVisible();
  await expect(page.locator('#modelNote')).toContainText('데이터 절약 모드');
  await page.waitForTimeout(800);
  expect(glbRequests).toBe(0);
  await page.locator('#load3d').click();
  await expect(page.locator('#viewer')).toHaveAttribute('data-scene','ready',{timeout:30000});
  expect(glbRequests).toBe(1);
});
