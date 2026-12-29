// node exportar.js
const {chromium}=require('playwright');(async()=>{const b=await chromium.launch();
const p=await b.newPage({viewport:{width:2220,height:1920},deviceScaleFactor:1});
await p.goto('file://'+__dirname+'/ano-novo.html');await p.evaluate(()=>document.fonts.ready);await p.waitForTimeout(300);
for(const f of['stories','feed'])await p.locator('#'+f).screenshot({path:`${__dirname}/ano-novo-${f}.png`});
console.log(JSON.stringify(await p.evaluate(()=>[...document.querySelectorAll('.arte')].map(a=>[a.id,...[...a.children].slice(1).map(e=>{const r=e.getBoundingClientRect();return [e.className||e.tagName,Math.round(r.top),Math.round(r.bottom),e.scrollWidth>e.clientWidth]})]))));
await b.close()})()
