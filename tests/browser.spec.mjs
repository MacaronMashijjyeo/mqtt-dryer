import {test, expect} from '@playwright/test';

async function appWithout3D(page) {
  await page.route('**/viewer.mjs',route=>route.abort());
  await page.route('https://fonts.googleapis.com/**',route=>route.abort());
}
test('mobile public app: default actual unknown, explicit simulation, no MQTT or writes',async({page})=>{
  const writes=[];
  page.on('websocket',ws=>writes.push(ws.url()));
  await appWithout3D(page);
  await page.goto('/');
  await expect(page).toHaveTitle(/DormDry/);
  await expect(page.locator('#sourceTitle')).toHaveText('실제 데이터 · 미연결');
  await expect(page.locator('#availableCount')).toHaveText('0');
  await expect(page.locator('.machine-card')).toHaveCount(3);
  await expect(page.locator('#modelNote')).toContainText('기본 건조기');
  await page.getByRole('button',{name:'시뮬레이션 체험',exact:true}).click();
  await expect(page.locator('#sourceTitle')).toContainText('실제 장비 데이터 아님');
  await expect(page.locator('#availableCount')).toHaveText('1');
  await page.locator('#scenario').selectOption('busy');
  await expect(page.locator('#availableCount')).toHaveText('0');
  await expect(page.locator('.machine-card .running')).toHaveCount(3);
  await page.locator('[data-machine="dryer-2"]').click();
  await expect(page.locator('#twinTitle')).toContainText('건조기 2');
  await page.getByRole('button',{name:'실제 데이터',exact:true}).click();
  await expect(page.locator('#availableCount')).toHaveText('0');
  await expect(page.locator('.machine-card .unknown')).toHaveCount(3);
  expect(writes).toEqual([]);
  expect(await page.locator('input[type=password]').count()).toBe(0);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:'test-results/dormdry-mobile.png',fullPage:true});
});

test('real API read-only data, stale handling, mode isolation and no silent simulation fallback',async({page})=>{
  await appWithout3D(page);
  let calls=0;
  await page.route('**/app-config.json',route=>route.fulfill({json:{schema:1,snapshotUrl:'https://status.example/api/status'}}));
  await page.route('https://status.example/api/status',route=>{
    calls++; expect(route.request().method()).toBe('GET');
    return route.fulfill({headers:{'Access-Control-Allow-Origin':'*'},json:{schema:1,source:'real',machines:[
      {id:'dryer-1',state:'running',observedAt:new Date().toISOString()},
      {id:'dryer-2',state:'available',observedAt:new Date(Date.now()-60000).toISOString()},
    ]}});
  });
  await page.goto('/');
  await expect(page.locator('#sourceTitle')).toContainText('API 관측');
  await expect(page.locator('[data-machine="dryer-1"] .state-pill')).toHaveText('사용 중');
  await expect(page.locator('[data-machine="dryer-2"] .state-pill')).toHaveText('연결 끊김');
  await expect(page.locator('#availableCount')).toHaveText('0');
  await page.locator('#demoMode').click(); const previous=calls;
  await page.waitForTimeout(5500); expect(calls).toBe(previous);
  await page.route('https://status.example/api/status',route=>route.fulfill({status:503,headers:{'Access-Control-Allow-Origin':'*'},body:'unavailable'}));
  await page.locator('#realMode').click();
  await expect(page.locator('#sourceDetail')).toContainText('가상 데이터로 대체하지 않습니다');
  await expect(page.locator('.machine-card .unknown')).toHaveCount(3);
});

test('late real response never overwrites simulation state',async({page})=>{
  await appWithout3D(page);
  await page.route('**/app-config.json',route=>route.fulfill({json:{schema:1,snapshotUrl:'https://status.example/api/status'}}));
  let release;
  await page.route('https://status.example/api/status',async route=>{
    await new Promise(resolve=>{release=resolve;});
    await route.fulfill({headers:{'Access-Control-Allow-Origin':'*'},json:{schema:1,source:'real',machines:[{id:'dryer-1',state:'available',observedAt:new Date().toISOString()}]}}).catch(()=>{});
  });
  await page.goto('/');
  await expect.poll(()=>Boolean(release)).toBe(true);
  await page.locator('#demoMode').click();await page.locator('#scenario').selectOption('busy');release();
  await expect(page.locator('.machine-card .running')).toHaveCount(3);
  await expect(page.locator('#sourceTitle')).toContainText('시뮬레이션');
});

const threeStub=`
class V {constructor(){this.x=0;this.y=0;this.z=0;}set(x,y,z){Object.assign(this,{x,y,z});}setScalar(){} }
export class Group {constructor(){this.position=new V();this.rotation=new V();this.scale=new V();this.children=[];}add(...items){this.children.push(...items);}clear(){this.children=[];}}
export class Scene extends Group {}
export class Color {constructor(){} }
export class PerspectiveCamera extends Group {updateProjectionMatrix(){} }
export class WebGLRenderer {constructor(){this.domElement=document.createElement('canvas');}setSize(){}setAnimationLoop(fn){window.__frame=fn;}}
export class GridHelper {} export class AxesHelper {} export class AmbientLight {} export class DirectionalLight extends Group {}
export class Box3 {constructor(){this.min={y:0};}setFromObject(){return this;}getSize(v){Object.assign(v,{x:1,y:1,z:1});}}
export class Vector3 extends V {} export class Mesh extends Group {} export class BoxGeometry {} export class MeshStandardMaterial {} export class ConeGeometry {}
export const MathUtils={degToRad:x=>x*Math.PI/180};`;
const mqttStub=`window.__published=[];window.__subscriptions=[];
window.mqtt={connect:(url,opts)=>{const handlers={};const client={connected:true,on:(e,f)=>{handlers[e]=f;},subscribe:(topics,opts,cb)=>{window.__subscriptions.push(topics);if(cb)cb(null,topics.map(topic=>({topic,qos:0})));},publish:(topic,payload,options)=>window.__published.push({topic,payload:JSON.parse(payload),options}),end:()=>{client.connected=false;handlers.close?.();}};window.__broker=(topic,data)=>handlers.message(topic,{toString:()=>JSON.stringify(data)});setTimeout(()=>handlers.connect?.(),0);return client;}};`;

test('lab regression: original pose subscription, manual RGB publish, off, sensor/manual isolation',async({page})=>{
  await page.route('https://cdn.jsdelivr.net/npm/mqtt@*/**',route=>route.fulfill({contentType:'text/javascript',body:mqttStub}));
  await page.route('https://cdn.jsdelivr.net/npm/three@*/**',route=>{
    const url=route.request().url();
    const body=url.includes('OrbitControls')?'export class OrbitControls {constructor(){this.target={set(){}};}update(){}}':
      url.includes('GLTFLoader')?"import {Group} from 'three';export class GLTFLoader{async loadAsync(){return {scene:new Group()};}}":threeStub;
    return route.fulfill({contentType:'text/javascript',body});
  });
  await page.goto('/lab.html');
  await expect(page.locator('#controlMode')).toBeVisible();
  await page.locator('#brokerKind').selectOption('cloud');
  await page.locator('#cloudUser').fill('test-owner');await page.locator('#cloudPass').fill('test-only-not-a-real-secret');
  await page.locator('#idInput').fill('dryer');await page.locator('#connBtn').click();
  await expect(page.locator('#connState')).toContainText('연결됨');
  expect(await page.evaluate(()=>window.__subscriptions.flat())).toContain('khu/pcomp/dryer/pose');
  await page.evaluate(()=>window.__broker('khu/pcomp/dryer/pose',{rx:30,ry:40,rz:50,t:Date.now()}));
  await expect(page.locator('#자세')).toContainText('30');
  await page.evaluate(()=>window.__broker('esp32/e072a1e6e010/status',{online:true,device_id:'e072a1e6e010',boot_id:'testboot',led:{rgb_max:24,commands:0,rgb:[0,0,0],last_rgb:[0,0,0]}}));
  await expect(page.locator('#ledState')).toContainText('RGB 명령 준비됨');
  await page.locator('#controlMode').selectOption('manual');
  await page.getByRole('button',{name:'빨강 (rx=180°)',exact:true}).click();
  await expect.poll(()=>page.evaluate(()=>window.__published.filter(p=>p.payload.cmd==='pulse').length)).toBeGreaterThan(0);
  const pulse=await page.evaluate(()=>window.__published.find(p=>p.payload.cmd==='pulse'));
  expect(pulse.topic).toBe('esp32/e072a1e6e010/led/set');expect(pulse.payload.rgb).toEqual([24,0,0]);expect(pulse.options).toEqual({qos:0,retain:false});
  await page.evaluate(()=>window.__broker('khu/pcomp/dryer/pose',{rx:10,ry:10,rz:10}));
  await expect(page.locator('#자세')).toContainText('180');
  await expect.poll(()=>page.evaluate(()=>window.__published.at(-1)?.payload.cmd)).toBe('off');
  await page.locator('#controlMode').selectOption('sensor');
  await page.evaluate(()=>window.__broker('khu/pcomp/dryer/pose',{rx:12,ry:13,rz:14}));
  await expect(page.locator('#자세')).toContainText('12');
  await page.screenshot({path:'test-results/lab-regression.png',fullPage:true});
});
