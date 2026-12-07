import {test, expect} from '@playwright/test';
import {execFileSync} from 'node:child_process';
import {mkdtempSync,readdirSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

test('saved vibration graph opens offline and explicitly labels simulation snapshot',async({page,context})=>{
  const directory=mkdtempSync(join(tmpdir(),'vibration-browser-'));
  try {
    execFileSync('python3',['tools/vibration_monitor.py','--demo','--seconds','.1','--port','0','--output',directory],{timeout:15000});
    const file=readdirSync(directory).find(name=>name.endsWith('.html'));
    await context.setOffline(true);
    await page.goto(pathToFileURL(join(directory,file)).href);
    await expect(page.locator('#source')).toContainText('저장된 분석 스냅샷');
    await expect(page.locator('#source')).toContainText('시뮬레이션');
    await expect(page.locator('.banner')).toContainText('판별기 미검증');
    await expect(page.locator('#stats')).toContainText('샘플: 50');
    await expect(page.locator('canvas')).toHaveCount(4);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    await page.screenshot({path:'test-results/vibration-offline-simulation.png',fullPage:true});
  } finally {rmSync(directory,{recursive:true,force:true});}
});

test('local signal dashboard displays mocked raw and derived traces without device control',async({page})=>{
  const sockets=[];page.on('websocket',s=>sockets.push(s.url()));
  const points=Array.from({length:150},(_,i)=>({uptime_ms:i*20,ax_g:.03*Math.sin(i*.4),ay_g:0,az_g:1,
    magnitude_g:Math.sqrt(1+(.03*Math.sin(i*.4))**2),vibration_g:Math.abs(.025*Math.sin(i*.4)),
    noise_excess_g:null,window_rms_g:.018,rms_above_noise_g:null,quality:'ok',window_ready:true}));
  await page.route('**/api/signal',route=>route.fulfill({json:{schema:1,source:'real',origin:'real',label:'sensor_rest',device_id:'e072a1e79cd0',
    connected:true,error:null,seconds_since_receive:0,samples:150,batches:3,invalid:0,duplicates:0,missing_batches:0,
    config:{sample_hz:50,highpass_hz:.5,lowpass_hz:15,window_seconds:2},noise_profile:null,
    machine_state:'unknown',classifier_validated:false,points}}));
  await page.goto('/tools/vibration_dashboard.html');
  await expect(page.locator('#source')).toHaveText('실제 MQTT 센서 데이터');
  await expect(page.locator('#stats')).toContainText('노이즈 프로필 없음');
  await expect(page.locator('.banner')).toContainText('확인 불가');
  await expect(page.locator('#method')).toContainText('XYZ 각각');
  expect(sockets).toEqual([]);
  expect(await page.locator('input[type=password]').count()).toBe(0);
  await page.screenshot({path:'test-results/vibration-mocked-data.png',fullPage:true});
});
