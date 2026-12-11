import {test, expect} from '@playwright/test';
import {readFile} from 'node:fs/promises';

// Serve the same pinned Three.js and Spark versions locally for a
// network-independent graphics test. This uses real Three.js/Spark/WebGL.
async function localThree(page) {
  await page.route('**/app-config.json',route=>route.fulfill({json:{schema:1,snapshotUrl:null}}));
  await page.route('https://cdn.jsdelivr.net/npm/three@0.180.0/**',async route=>{
    const suffix=new URL(route.request().url()).pathname.split('/three@0.180.0/')[1];
    const body=await readFile(new URL('../node_modules/three/'+suffix,import.meta.url));
    await route.fulfill({contentType:'text/javascript',headers:{'Access-Control-Allow-Origin':'*'},body});
  });
  await page.route('https://cdn.jsdelivr.net/npm/@sparkjsdev/spark@2.4.0/**',async route=>{
    const suffix=new URL(route.request().url()).pathname.split('/spark@2.4.0/')[1];
    const body=await readFile(new URL('../node_modules/@sparkjsdev/spark/'+suffix,import.meta.url));
    await route.fulfill({contentType:'text/javascript',headers:{'Access-Control-Allow-Origin':'*'},body});
  });
  await page.route('https://fonts.googleapis.com/**',route=>route.abort());
  await page.route('https://cdn.jsdelivr.net/gh/orioncactus/**',route=>route.abort());
}

test('3D laundry room: lazy-loaded splat capture, target tinted by state, no GLB and no WebSocket',async({page})=>{
  // Software WebGL draws ~500k splats slowly; the generous limit only covers that.
  test.setTimeout(150000);
  await localThree(page);
  let splatRequests=0,glbRequests=0;const sockets=[];
  page.on('request',request=>{if(request.url().endsWith('/laundry-room.spz'))splatRequests++;if(request.url().endsWith('.glb'))glbRequests++;});
  page.on('websocket',socket=>sockets.push(socket.url()));
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  await page.goto('/');
  // Status first: the ~10 MB capture is not fetched until the panel nears the viewport.
  await expect(page.locator('#stateLabel')).toHaveText('확인 불가');
  await page.waitForTimeout(500);
  expect(splatRequests).toBe(0);
  await page.locator('#viewer').scrollIntoViewIfNeeded();
  await expect(page.locator('#viewer')).toHaveAttribute('data-scene','ready',{timeout:30000});
  await expect(page.locator('#viewer canvas')).toBeVisible();
  await expect(page.locator('#modelFallback')).toBeHidden();
  await expect(page.locator('#viewer')).toHaveAttribute('data-splats','516147');
  await expect(page.locator('#viewer')).toHaveAttribute('data-target-state','unknown');
  // Software WebGL in CI is too slow to keep drawing ~500k splats while the
  // page is inspected, so let one frame place the tag, then scroll away to
  // pause the render loop (the tag keeps its last position).
  // Visual checks of the splat are done on a real GPU (docs/VALIDATION.md).
  await expect(page.locator('#viewer .twin-tag')).toHaveText('대상 건조기');
  await page.evaluate(()=>scrollTo(0,0));
  await expect(page.locator('#viewer')).not.toBeInViewport();
  const [tagBox,viewBox]=await page.evaluate(()=>[document.querySelector('#viewer .twin-tag'),document.querySelector('#viewer')].map(e=>{const r=e.getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height};}));
  expect(tagBox.x).toBeGreaterThanOrEqual(viewBox.x);
  expect(tagBox.y).toBeGreaterThanOrEqual(viewBox.y);
  // The tag stays inside the panel, above the target in the capture.
  expect(tagBox.x+tagBox.width).toBeLessThanOrEqual(viewBox.x+viewBox.width);
  expect(tagBox.y+tagBox.height).toBeLessThanOrEqual(viewBox.y+viewBox.height/2);
  await expect(page.locator('#viewer')).toHaveAttribute('data-running','false');

  await page.locator('#demoMode').click();
  await page.locator('#scenario').selectOption('busy');
  await expect(page.locator('#viewer')).toHaveAttribute('data-running','true');
  await expect(page.locator('#viewer')).toHaveAttribute('data-target-state','running');
  await expect(page.locator('#twinState')).toHaveText('작동 중');
  await page.locator('#scenario').selectOption('available');
  await expect(page.locator('#viewer')).toHaveAttribute('data-target-state','not-running');
  await page.locator('#exitDemo').click();
  await expect(page.locator('#viewer')).toHaveAttribute('data-target-state','unknown');
  expect(splatRequests).toBe(1);expect(glbRequests).toBe(0);expect(sockets).toEqual([]);expect(errors).toEqual([]);
  expect(await page.locator('#viewer canvas').evaluate(canvas=>canvas.width>0&&canvas.height>0)).toBe(true);
});

test('data-saver mode waits for an explicit tap before downloading the 3D room',async({page})=>{
  test.setTimeout(60000);
  await page.addInitScript(()=>Object.defineProperty(navigator,'connection',{configurable:true,value:{saveData:true}}));
  await localThree(page);
  let splatRequests=0;page.on('request',request=>{if(request.url().endsWith('/laundry-room.spz'))splatRequests++;});
  await page.goto('/');
  await page.locator('#viewer').scrollIntoViewIfNeeded();
  await expect(page.locator('#load3d')).toBeVisible();
  await expect(page.locator('#modelNote')).toContainText('데이터 절약 모드');
  await page.waitForTimeout(800);
  expect(splatRequests).toBe(0);
  await page.locator('#load3d').click();
  await expect(page.locator('#viewer')).toHaveAttribute('data-scene','ready',{timeout:30000});
  expect(splatRequests).toBe(1);
});
