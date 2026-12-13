import {test, expect} from '@playwright/test';

async function appWithout3D(page) {
  // Unit/browser fixtures never depend on the currently deployed live endpoint.
  await page.route('**/app-config.json',route=>route.fulfill({json:{schema:1,snapshotUrl:null}}));
  await page.route('**/viewer.mjs*',route=>route.abort());
  await page.route('https://fonts.googleapis.com/**',route=>route.abort());
  await page.route('https://cdn.jsdelivr.net/gh/orioncactus/**',route=>route.abort());
  await page.route('https://cdn.jsdelivr.net/npm/@fontsource/**',route=>route.abort());
}
const realApi=async(page,machines,status=200)=>{
  await page.route('**/app-config.json',route=>route.fulfill({json:{schema:1,snapshotUrl:'https://status.example/api/status'}}));
  await page.route('https://status.example/api/status',route=>status===200
    ?route.fulfill({headers:{'Access-Control-Allow-Origin':'*'},json:{schema:1,source:'real',machines:machines()}})
    :route.fulfill({status,headers:{'Access-Control-Allow-Origin':'*'},body:'unavailable'}));
};
const ago=ms=>new Date(Date.now()-ms).toISOString();
// Words that would claim the dryer is free. "Not running" must never read as "available".
const FORBIDDEN=/사용 가능|이용 가능|비어 있어|B1|장비 3대/;
const noOverflow=page=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth);

test('mobile public app: target-centred layout, honest default, explicit simulation, no MQTT or writes',async({page})=>{
  const writes=[];
  page.on('websocket',ws=>writes.push(ws.url()));
  await appWithout3D(page);
  await page.goto('/');
  await expect(page).toHaveTitle(/DormDry/);
  await expect(page.locator('.place')).toHaveText('기숙사 5층 세탁실');
  await expect(page.locator('.target-line')).toContainText('2단 타워 옆 건조기');
  await expect(page.locator('#sourceBadgeText')).toHaveText('NOT CONNECTED');
  await expect(page.locator('#stateLabel')).toHaveText('확인 불가');
  await expect(page.locator('#statusCard')).toHaveAttribute('data-state','unknown');
  await expect(page.locator('#facts')).toContainText('API 미연결');
  // Room: four machines under the shelf + a two-tier tower; only the one next to the tower is monitored.
  await expect(page.locator('#roomMap .row-units .unit')).toHaveCount(4);
  await expect(page.locator('#roomMap .tower .unit')).toHaveCount(2);
  await expect(page.locator('#roomMap .dryer.target')).toHaveCount(1);
  await expect(page.locator('#roomMap .row-units .unit').last()).toHaveClass(/target/);
  await expect(page.locator('#roomMap .off-label')).toHaveText(Array(5).fill('대상 외'));
  await expect(page.locator('#otherDryers')).toHaveCount(0);
  await expect(page.locator('#availableCount')).toHaveCount(0);
  // 3D is lazy: once the panel is in view, a CDN/WebGL failure falls back to the drawing.
  await page.locator('#viewer').scrollIntoViewIfNeeded();
  await expect(page.locator('#modelNote')).toContainText('기본 그림');
  await page.evaluate(()=>scrollTo(0,0));
  expect(await page.locator('body').innerText()).not.toMatch(FORBIDDEN);

  await page.getByRole('button',{name:'시뮬레이션 체험',exact:true}).click();
  await expect(page.locator('#simBar')).toBeVisible();
  await expect(page.locator('#sourceBadgeText')).toHaveText('SIMULATION');
  await expect(page.locator('#sourceTag')).toHaveText('시뮬레이션');
  await expect(page.locator('#stateLabel')).toHaveText('작동 중');
  await expect(page.locator('#facts')).toContainText('(가상)');
  await expect(page.locator('#facts')).toContainText('가상 데이터');
  for(const [scenario,label] of [['available','작동 중 아님'],['offline','확인 불가'],['busy','작동 중'],['cycle','작동 중']]){
    await page.locator('#scenario').selectOption(scenario);
    await expect(page.locator('#stateLabel')).toHaveText(label);
    expect(await page.locator('body').innerText()).not.toMatch(FORBIDDEN);
  }
  await page.locator('#scenario').selectOption('available');
  // The guide always warns that a stopped dryer may still hold someone's laundry.
  await expect(page.locator('.legend [data-state="not-running"]')).toContainText('빨래가 남아 있을 수');
  await expect(page.locator('#roomMap')).toHaveAttribute('data-state','not-running');

  await page.locator('#exitDemo').click();
  await expect(page.locator('#simBar')).toBeHidden();
  await expect(page.locator('#stateLabel')).toHaveText('확인 불가');
  await expect(page.locator('#sourceBadgeText')).toHaveText('NOT CONNECTED');
  await expect(page.locator('#facts')).not.toContainText('가상');
  expect(writes).toEqual([]);
  expect(await page.locator('input[type=password]').count()).toBe(0);
  expect(await noOverflow(page)).toBe(true);
  await page.screenshot({path:'test-results/dormdry-mobile.png',fullPage:true});
  await page.setViewportSize({width:360,height:780});
  expect(await noOverflow(page)).toBe(true);
});

test('real API read-only data, target only, stale handling, mode isolation and no silent simulation fallback',async({page})=>{
  await appWithout3D(page);
  let calls=0;
  await page.route('**/app-config.json',route=>route.fulfill({json:{schema:1,snapshotUrl:'https://status.example/api/status'}}));
  await page.route('https://status.example/api/status',route=>{
    calls++; expect(route.request().method()).toBe('GET');
    return route.fulfill({headers:{'Access-Control-Allow-Origin':'*'},json:{schema:1,source:'real',machines:[
      {id:'dryer-1',state:'running',observedAt:ago(0)},
      {id:'dryer-2',state:'available',observedAt:ago(60000)},
      {id:'dryer-3',state:'running',observedAt:ago(0)},
    ]}});
  });
  await page.goto('/');
  await expect(page.locator('#stateLabel')).toHaveText('작동 중');
  await expect(page.locator('#sourceBadgeText')).toHaveText('LIVE');
  await expect(page.locator('#sourceTag')).toHaveText('실제 데이터');
  await expect(page.locator('#facts')).toContainText('실시간');
  // No changedAt in the current contract: the start time is not invented.
  await expect(page.locator('#facts')).toContainText('서버 미제공');
  // Data for unmonitored IDs is never shown as another dryer's state.
  // Unmonitored dryers keep only their "대상 외" label; no state is drawn on them.
  expect(await page.locator('#roomMap .unit:not(.target)').allInnerTexts()).toEqual(Array(5).fill('대상 외'));
  // Only the target dryer may show the running drum effect.
  expect(await page.locator('#roomMap .unit:not(.target) .drum').evaluateAll(els=>els.map(e=>getComputedStyle(e).opacity))).toEqual(Array(5).fill('0'));
  await expect(page.locator('#roomMap .dryer.target .drum')).toHaveCSS('opacity','1');
  await page.locator('#demoMode').click(); const previous=calls;
  await page.waitForTimeout(5500); expect(calls).toBe(previous);
  await page.route('https://status.example/api/status',route=>route.fulfill({status:503,headers:{'Access-Control-Allow-Origin':'*'},body:'unavailable'}));
  await page.locator('#realMode').click();
  await expect(page.locator('#stateLabel')).toHaveText('확인 불가');
  await expect(page.locator('#sourceBadgeText')).toHaveText('SERVER ERROR');
  await expect(page.locator('#facts')).toContainText('서버 응답 없음');
  await expect(page.locator('#sourceTag')).toHaveText('실제 데이터');
  await expect(page.locator('#facts')).not.toContainText('가상');
  await page.screenshot({path:'test-results/dormdry-server-error.png',fullPage:true});
});

test('stale real observation is signal lost; fresh not-running never reads as available',async({page})=>{
  await appWithout3D(page);
  let state='running', age=60000;
  await realApi(page,()=>[{id:'dryer-1',state,observedAt:ago(age)}]);
  await page.goto('/');
  await expect(page.locator('#sourceBadgeText')).toHaveText('SIGNAL LOST');
  await expect(page.locator('#stateLabel')).toHaveText('확인 불가');
  await expect(page.locator('#facts')).toContainText('1분 전');
  await expect(page.locator('#facts')).toContainText('끊김');
  state='available'; age=0;
  await expect(page.locator('#stateLabel')).toHaveText('작동 중 아님',{timeout:8000});
  await expect(page.locator('#statusCard')).toHaveAttribute('data-state','not-running');
  await expect(page.locator('.legend [data-state="not-running"]')).toContainText('빨래가 남아 있을 수');
  expect(await page.locator('body').innerText()).not.toMatch(FORBIDDEN);
  // The NOT RUNNING state colour is grey, not green.
  const dot=await page.locator('#statusCard .state-dot').evaluate(e=>getComputedStyle(e).backgroundColor);
  expect(dot).toBe('rgb(138, 144, 153)');
});

test('missing configuration stays unknown and explains why',async({page})=>{
  await appWithout3D(page);
  await page.route('**/app-config.json',route=>route.fulfill({status:404,body:'missing'}));
  await page.goto('/');
  await expect(page.locator('#stateLabel')).toHaveText('확인 불가');
  await expect(page.locator('#sourceBadgeText')).toHaveText('NOT CONNECTED');
  await expect(page.locator('#dataExplanation')).toContainText('설정 파일을 불러오지 못했어요');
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
  await page.waitForTimeout(1500);
  await expect(page.locator('#stateLabel')).toHaveText('작동 중');
  await expect(page.locator('#sourceBadgeText')).toHaveText('SIMULATION');
});

test('layout: data mode then status first on mobile; desktop left column has no gap under the room map',async({page})=>{
  await appWithout3D(page);
  const tops=async()=>{const r={};for(const [k,s] of Object.entries({demo:'.demo',room:'.room',status:'#statusCard',twin:'.twin-panel',guide:'.guide'})) r[k]=await page.locator(s).boundingBox();return r;};
  await page.goto('/');
  let b=await tops();
  const order=Object.entries(b).sort((x,y)=>x[1].y-y[1].y).map(([k])=>k);
  // The status comes right after the mode switch so it is on the first screen.
  expect(order).toEqual(['demo','status','room','twin','guide']);
  expect(await noOverflow(page)).toBe(true);
  await page.setViewportSize({width:1280,height:900});
  b=await tops();
  // Left column: data mode (top-left) -> room -> 3D twin -> guide, each 30px apart
  // (room for the window titles that sit on each window's top border).
  for(const k of ['room','twin','guide']) expect(Math.round(b[k].x)).toBe(Math.round(b.demo.x));
  expect(Math.round(b.demo.y)).toBe(Math.round(b.status.y));
  expect(b.room.y-(b.demo.y+b.demo.height)).toBeLessThanOrEqual(34);
  expect(b.twin.y-(b.room.y+b.room.height)).toBeLessThanOrEqual(34);
  // Right column: the status card.
  expect(b.status.x).toBeGreaterThan(b.demo.x+b.demo.width);
  expect(await noOverflow(page)).toBe(true);
  await page.screenshot({path:'test-results/dormdry-desktop.png',fullPage:true});
});

test('responsive: nothing spills sideways and the room map cells stay equal and apart, 280-1600px',async({page})=>{
  await appWithout3D(page);
  await page.goto('/');
  for(const width of [280,320,375,480,600,768,899,900,1024,1280,1600]){
    await page.setViewportSize({width,height:900});
    expect(await noOverflow(page),`page overflow at ${width}px`).toBe(true);
    const r=await page.evaluate(()=>{
      const R=e=>e.getBoundingClientRect();
      const stage=R(document.querySelector('#roomMap')),units=[...document.querySelectorAll('#roomMap .unit')].map(R);
      const hit=(a,b)=>a.left<b.right-.5&&b.left<a.right-.5&&a.top<b.bottom-.5&&b.top<a.bottom-.5;
      return {count:units.length,
        inside:units.every(u=>u.left>=stage.left-.5&&u.right<=stage.right+.5&&u.top>=stage.top-.5&&u.bottom<=stage.bottom+.5),
        overlap:units.some((a,i)=>units.some((b,k)=>k>i&&hit(a,b))),
        sizeSpread:Math.max(...units.map(u=>u.width),...units.map(u=>u.height))-Math.min(...units.map(u=>u.width),...units.map(u=>u.height))};
    });
    expect(r.count).toBe(6);
    expect(r.inside,`machines inside the map at ${width}px`).toBe(true);
    expect(r.overlap,`machines apart at ${width}px`).toBe(false);
    expect(r.sizeSpread,`equal square machines at ${width}px`).toBeLessThan(1);
  }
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
