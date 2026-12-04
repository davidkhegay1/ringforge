// usage: node shot.js out.png width height 'items-json' [size] [cols]
const {chromium}=require('playwright');
(async()=>{const [out,w,h,items,size,cols]=process.argv.slice(2);
const b=await chromium.launch({args:['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
const p=await b.newPage({viewport:{width:+w,height:+h},deviceScaleFactor:2});
p.on('pageerror',e=>console.log('pageerror',e.message));
const q=new URLSearchParams({items,size:size||300,cols:cols||4});
await p.goto('http://127.0.0.1:8770/view.html?'+q.toString());
await p.waitForFunction(()=>document.title==='READY',{timeout:300000});
await p.screenshot({path:out});await b.close();console.log('saved',out);})();
