const {chromium}=require('playwright'); const fs=require('fs');
(async()=>{const [file,outdir,n,size,dist,h,ly]=process.argv.slice(2);
const b=await chromium.launch({args:['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
const p=await b.newPage({viewport:{width:+size,height:+size}});
await p.goto(`http://127.0.0.1:8770/turntable.html?file=${file}&size=${size}&dist=${dist}&h=${h}&ly=${ly}`);
await p.waitForFunction(()=>document.title==='READY',{timeout:300000});
fs.mkdirSync(outdir,{recursive:true});
for(let k=0;k<+n;k++){const url=await p.evaluate(([k,n])=>window.frame(k,n),[k,+n]);
 fs.writeFileSync(`${outdir}/f${String(k).padStart(3,'0')}.png`,Buffer.from(url.split(',')[1],'base64'));}
await b.close();console.log('frames',n);})();
