import assert from 'node:assert/strict';
const {chromium}=await import(process.env.PLAYWRIGHT_MODULE || 'playwright');
const b=await chromium.launch({executablePath:process.env.CHROMIUM_PATH || '/usr/bin/chromium',headless:true,args:['--no-sandbox']});
try {
const p=await b.newPage();
await p.addInitScript(()=>{globalThis.EventSource=class {constructor(){globalThis.stream=this;}};globalThis.emitTransport=(playing)=>stream.onmessage({data:JSON.stringify({playing,pattern:0,pattern_revision:0,revision:1})});});
let first=true;
await p.route('**/api/tool',async route=>{
 const data=route.request().postDataJSON();
 const response=await route.fetch();
 if(first && data.name==='pattern.read_preview'){first=false;await p.evaluate(()=>emitTransport(true));}
 await route.fulfill({response});
});
await p.goto(process.argv[2] || 'http://127.0.0.1:8735');
await p.waitForFunction(()=>document.querySelector('#studio-status').textContent==='Stop playback to read the assigned kit.');
await p.evaluate(()=>emitTransport(false));
await p.waitForFunction(()=>document.querySelector('#studio-status').textContent.includes('loaded.'),null,{timeout:5000});
assert.equal(await p.locator('#kit-panel').isVisible(),true);
console.log(JSON.stringify({status:await p.locator('#studio-status').textContent(),kitVisible:await p.locator('#kit-panel').isVisible()}));
} finally {
 await b.close();
}
