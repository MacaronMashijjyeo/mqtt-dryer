import {test, expect} from '@playwright/test';
import {readFile} from 'node:fs/promises';

test('real Three.js renderer loads shared dryer.glb; demo has no WebSocket connection',async({page})=>{
  test.setTimeout(60000);
  // Serve the same pinned Three.js version locally for a network-independent
  // graphics test. Unlike the lab regression, this uses real Three.js/WebGL.
  await page.route('https://cdn.jsdelivr.net/npm/three@0.180.0/**',async route=>{
    const suffix=new URL(route.request().url()).pathname.split('/three@0.180.0/')[1];
    const body=await readFile(new URL('../node_modules/three/'+suffix,import.meta.url));
    await route.fulfill({contentType:'text/javascript',headers:{'Access-Control-Allow-Origin':'*'},body});
  });
  await page.route('https://fonts.googleapis.com/**',route=>route.abort());
  await page.route('https://cdn.jsdelivr.net/gh/orioncactus/**',route=>route.abort());
  let glbRequests=0;const sockets=[];
  page.on('request',request=>{if(request.url().endsWith('/dryer.glb'))glbRequests++;});
  page.on('websocket',socket=>sockets.push(socket.url()));
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  await page.goto('/');
  await expect(page.locator('#viewer canvas')).toBeVisible({timeout:30000});
  await expect(page.locator('#modelFallback')).toBeHidden();
  await expect(page.locator('#viewer')).toHaveAttribute('data-running','false');
  await page.locator('#demoMode').click();
  await page.locator('#scenario').selectOption('busy');
  await expect(page.locator('#viewer')).toHaveAttribute('data-running','true');
  await expect(page.locator('#twinState')).toHaveText('작동 중');
  await page.waitForTimeout(300);
  expect(glbRequests).toBe(1);expect(sockets).toEqual([]);expect(errors).toEqual([]);
  expect(await page.locator('#viewer canvas').evaluate(canvas=>canvas.width>0&&canvas.height>0)).toBe(true);
  await page.screenshot({path:'test-results/dormdry-mobile-3d-simulation.png',fullPage:true});
});
