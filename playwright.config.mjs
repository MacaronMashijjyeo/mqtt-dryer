import {defineConfig} from '@playwright/test';
export default defineConfig({
  testDir:'./tests', testMatch:'**/*.spec.mjs', timeout:30000,
  use:{baseURL:'http://127.0.0.1:8799', headless:true, viewport:{width:390,height:844},
    launchOptions:{args:['--enable-unsafe-swiftshader'], ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH ? {executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH} : {})}},
  webServer:{command:'python3 -m http.server 8799 --bind 127.0.0.1',url:'http://127.0.0.1:8799',reuseExistingServer:false,timeout:15000},
  reporter:'list', workers:1,
});
