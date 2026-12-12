import {test, expect} from '@playwright/test';
import {readFile} from 'node:fs/promises';

// Serve the same pinned Three.js version locally for a network-independent
// graphics test. This uses real Three.js/WebGL.
async function localThree(page) {
  await page.route('**/app-config.json',route=>route.fulfill({json:{schema:1,snapshotUrl:null}}));
  await page.route('https://cdn.jsdelivr.net/npm/three@0.180.0/**',async route=>{
    const suffix=new URL(route.request().url()).pathname.split('/three@0.180.0/')[1];
    const body=await readFile(new URL('../node_modules/three/'+suffix,import.meta.url));
    await route.fulfill({contentType:'text/javascript',headers:{'Access-Control-Allow-Origin':'*'},body});
  });
  await page.route('https://fonts.googleapis.com/**',route=>route.abort());
  await page.route('https://cdn.jsdelivr.net/gh/orioncactus/**',route=>route.abort());
  await page.route('https://cdn.jsdelivr.net/npm/@fontsource/**',route=>route.abort());
}

test('3D laundry room: lazy-loaded room scan, target dryer photo box with state glow and vibration, no WebSocket',async({page})=>{
  test.setTimeout(120000);
  await localThree(page);
  let roomRequests=0,oldModelRequests=0,photoRequests=0;const sockets=[];
  page.on('request',request=>{const url=request.url();if(url.endsWith('/laundry-room.glb'))roomRequests++;if(url.endsWith('/dryer.glb')||url.endsWith('.spz'))oldModelRequests++;if(url.endsWith('/target-dryer-front.jpg'))photoRequests++;});
  page.on('websocket',socket=>sockets.push(socket.url()));
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  // A shorter phone screen, so the 3D panel starts well past the 100 px preload
  // margin (on taller phones the compact layout puts it within that margin).
  await page.setViewportSize({width:390,height:700});
  await page.goto('/');
  // Status first: the ~6 MB room scan is not fetched until the panel nears the viewport.
  await expect(page.locator('#stateLabel')).toHaveText('확인 불가');
  await page.waitForTimeout(500);
  expect(roomRequests).toBe(0);
  await page.locator('#viewer').scrollIntoViewIfNeeded();
  await expect(page.locator('#viewer')).toHaveAttribute('data-scene','ready',{timeout:30000});
  await expect(page.locator('#viewer canvas')).toBeVisible();
  await expect(page.locator('#modelFallback')).toBeHidden();
  await expect(page.locator('#viewer')).toHaveAttribute('data-room','mesh');
  // The scanned target dryer is cut out of the room mesh for the photo box.
  expect(Number(await page.locator('#viewer').getAttribute('data-cut-triangles'))).toBeGreaterThan(500);
  await expect(page.locator('#viewer')).toHaveAttribute('data-target-state','unknown');
  // The photo box stands in for the target; it only vibrates while running.
  await expect(page.locator('#viewer')).toHaveAttribute('data-target-model','photo');
  await expect(page.locator('#viewer')).toHaveAttribute('data-motion','still');
  // Let one frame place the tag, then scroll away to pause the render loop
  // (the tag keeps its last position), which keeps software WebGL in CI fast.
  // Visual checks are done on a real GPU (docs/VALIDATION.md).
  await expect(page.locator('#viewer .twin-tag')).toHaveText('대상 건조기');
  await page.evaluate(()=>scrollTo(0,0));
  await expect(page.locator('#viewer')).not.toBeInViewport();
  const [tagBox,viewBox]=await page.evaluate(()=>[document.querySelector('#viewer .twin-tag'),document.querySelector('#viewer')].map(e=>{const r=e.getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height};}));
  expect(tagBox.x).toBeGreaterThanOrEqual(viewBox.x);
  expect(tagBox.y).toBeGreaterThanOrEqual(viewBox.y);
  // The tag stays inside the panel, above the target.
  expect(tagBox.x+tagBox.width).toBeLessThanOrEqual(viewBox.x+viewBox.width);
  expect(tagBox.y+tagBox.height).toBeLessThanOrEqual(viewBox.y+viewBox.height/2);
  await expect(page.locator('#viewer')).toHaveAttribute('data-running','false');

  await page.locator('#demoMode').click();
  await page.locator('#scenario').selectOption('busy');
  await expect(page.locator('#viewer')).toHaveAttribute('data-running','true');
  await expect(page.locator('#viewer')).toHaveAttribute('data-target-state','running');
  await expect(page.locator('#viewer')).toHaveAttribute('data-motion','vibrating');
  await expect(page.locator('#twinState')).toHaveText('작동 중');
  await page.locator('#scenario').selectOption('available');
  await expect(page.locator('#viewer')).toHaveAttribute('data-target-state','not-running');
  await expect(page.locator('#viewer')).toHaveAttribute('data-motion','still');
  await page.locator('#exitDemo').click();
  await expect(page.locator('#viewer')).toHaveAttribute('data-target-state','unknown');
  await expect(page.locator('#viewer')).toHaveAttribute('data-motion','still');
  expect(roomRequests).toBe(1);expect(photoRequests).toBe(1);expect(oldModelRequests).toBe(0);expect(sockets).toEqual([]);expect(errors).toEqual([]);
  expect(await page.locator('#viewer canvas').evaluate(canvas=>canvas.width>0&&canvas.height>0)).toBe(true);
});

test('reduced motion keeps the dryer still even while running',async({page})=>{
  test.setTimeout(150000);
  await page.emulateMedia({reducedMotion:'reduce'});
  await localThree(page);
  await page.goto('/');
  await page.locator('#demoMode').click();
  await page.locator('#scenario').selectOption('busy');
  await page.locator('#viewer').scrollIntoViewIfNeeded();
  await expect(page.locator('#viewer')).toHaveAttribute('data-scene','ready',{timeout:60000});
  await page.evaluate(()=>scrollTo(0,0));
  await expect(page.locator('#viewer')).toHaveAttribute('data-target-state','running');
  await expect(page.locator('#viewer')).toHaveAttribute('data-motion','still');
});

test('data-saver mode waits for an explicit tap before downloading the 3D room',async({page})=>{
  test.setTimeout(60000);
  await page.addInitScript(()=>Object.defineProperty(navigator,'connection',{configurable:true,value:{saveData:true}}));
  await localThree(page);
  let roomRequests=0;page.on('request',request=>{if(request.url().endsWith('/laundry-room.glb'))roomRequests++;});
  await page.goto('/');
  await page.locator('#viewer').scrollIntoViewIfNeeded();
  await expect(page.locator('#load3d')).toBeVisible();
  await expect(page.locator('#modelNote')).toContainText('데이터 절약 모드');
  await page.waitForTimeout(800);
  expect(roomRequests).toBe(0);
  await page.locator('#load3d').click();
  await expect(page.locator('#viewer')).toHaveAttribute('data-scene','ready',{timeout:30000});
  expect(roomRequests).toBe(1);
});
