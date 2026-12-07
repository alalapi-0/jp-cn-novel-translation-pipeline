const {chromium}=require('playwright');
const http=require('node:http');
const fs=require('node:fs');
const path=require('node:path');
(async()=>{
 let proxy=null;
 let base=process.argv[2];
 const nonce=process.env.LN_PUBLIC_FIXTURE_NONCE;
 const sockets=new Set();
 if(base==='--unix-fixture'){
  if(!/^[a-f0-9]{48}$/.test(nonce||''))throw Error('missing public fixture nonce');
  const socketPath=process.argv[3];
  proxy=http.createServer((request,response)=>{
   const prefix=/^\/__rr\/(?:light-novel\/|v1\/(?:manifest$|feedback(?:\/|$)|resources\/))/;
   if(!['GET','POST'].includes(request.method)||(!prefix.test(request.url)&&!(request.method==='GET'&&request.url==='/api/novel/review'))||request.headers['x-ln-public-fixture']!==nonce){response.writeHead(403).end();return;}
   const headers={...request.headers};delete headers['x-ln-public-fixture'];
   const upstream=http.request({socketPath,path:request.url,method:request.method,headers},reply=>{
    const forwarded={...reply.headers};delete forwarded['location'];
    response.writeHead(reply.statusCode,forwarded);reply.pipe(response);
   });
   let size=0;request.on('data',chunk=>{size+=chunk.length;if(size>3*1048576){upstream.destroy();request.destroy();}});
   upstream.on('error',()=>{if(!response.headersSent)response.writeHead(502);response.end();});request.pipe(upstream);
  });
  proxy.on('connect',request=>request.destroy());proxy.on('upgrade',(_request,socket)=>socket.destroy());
  proxy.on('connection',socket=>{sockets.add(socket);socket.on('close',()=>sockets.delete(socket));});
  await new Promise(resolve=>proxy.listen(0,'127.0.0.1',resolve));base='http://127.0.0.1:'+proxy.address().port;
 }
 let browser;
 try{
 browser=await chromium.launch({headless:true,chromiumSandbox:true,...(process.env.LN_UI_CHROMIUM?{executablePath:process.env.LN_UI_CHROMIUM}:{}),...(process.env.LN_SYNTHETIC_CHECK_ROOT?{args:['--disable-setuid-sandbox']}:{})});

 const sandboxPage=await browser.newPage();await sandboxPage.goto('chrome://sandbox/');
 const sandboxText=await sandboxPage.locator('body').innerText();
 const namespaceSandbox=/PID namespaces\s+Yes/i.test(sandboxText);const seccompSandbox=/Seccomp-BPF sandbox\s+Yes/i.test(sandboxText);
 if(!namespaceSandbox||!seccompSandbox)throw Error('required namespace/seccomp sandbox unavailable');
 await sandboxPage.close();
 const page=await browser.newPage({viewport:{width:1100,height:850},serviceWorkers:'block',...(nonce?{extraHTTPHeaders:{'X-LN-Public-Fixture':nonce}}:{})});
 await page.route('**/*',route=>new URL(route.request().url()).origin===new URL(base).origin?route.continue():route.abort());const errors=[];const requests=[];
 page.on('pageerror',e=>errors.push(String(e)));page.on('console',m=>{if(m.type()==='error')errors.push(m.text());});
 page.on('request',r=>requests.push({method:r.method(),url:r.url()}));
 await page.goto(base+'/__rr/light-novel/');
 await page.waitForFunction(()=>document.querySelector('#novel-status').textContent==='日常书目暂无作品。');
 await page.locator('#recover').click();await page.waitForFunction(()=>document.querySelector('#status').textContent.startsWith('失败待核：'));
 await page.locator('#identity').fill('invalid/identity');await page.locator('#lookup').click();
 await page.waitForFunction(()=>document.querySelector('#status').textContent==='失败待核：请输入反馈编号');
 if(process.env.LN_RR_EVIDENCE_DIR){fs.mkdirSync(process.env.LN_RR_EVIDENCE_DIR,{recursive:true});await page.screenshot({path:path.join(process.env.LN_RR_EVIDENCE_DIR,'desktop-empty-error.png'),fullPage:true});}
 await page.locator('#description').fill('PUBLIC browser fixture feedback');
 await page.locator('#files').setInputFiles({name:'public.txt',mimeType:'text/plain',buffer:Buffer.from('PUBLIC')});
 await page.locator('#submit').click();
 await page.waitForFunction(()=>document.querySelector('#status').textContent==='待Agent读取');
 const id=await page.locator('#identity').inputValue();
 await page.locator('#submit').click();await page.waitForFunction(()=>document.querySelector('#status').textContent==='待Agent读取');
 if(await page.locator('#identity').inputValue()!==id)throw Error('duplicate submission changed identity');
 if(requests.filter(r=>r.method==='POST'&&new URL(r.url).pathname==='/__rr/v1/feedback').length!==1)throw Error('unexpected duplicate POST');
 if(process.env.LN_RR_EVIDENCE_DIR)await page.screenshot({path:path.join(process.env.LN_RR_EVIDENCE_DIR,'desktop-saved.png'),fullPage:true});
 if(!id.startsWith('rrfb_'))throw Error('missing receipt');
 await page.reload();await page.locator('#identity').fill(id);await page.locator('#lookup').click();
 await page.waitForFunction(()=>document.querySelector('#status').textContent==='待Agent读取');
 await page.setViewportSize({width:390,height:844});
 if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw Error('mobile overflow');
 await page.locator('#description').focus();await page.keyboard.press('Tab');
 if(await page.locator('#expected').evaluate(e=>e!==document.activeElement))throw Error('keyboard order');
 await page.locator('a').first().focus();
 const border=await page.locator('section').first().boundingBox();if(!border||border.width<200)throw Error('layout absent');
 if(process.env.LN_RR_EVIDENCE_DIR)await page.screenshot({path:path.join(process.env.LN_RR_EVIDENCE_DIR,'mobile-saved.png'),fullPage:true});
 if(errors.length)throw Error(JSON.stringify(errors));
 console.log(JSON.stringify({fixture:true,host_browser:!!proxy,empty_error:true,duplicate_idempotent:true,desktop:true,mobile390:true,keyboard:true,namespace_sandbox:namespaceSandbox,seccomp_sandbox:seccompSandbox,feedback_id:id,attachment:true,reload_query:true,console_errors:errors.length,request_count:requests.length,requests:requests.map(x=>x.method+' '+new URL(x.url).pathname)}));
 }finally{if(browser)await browser.close();if(proxy){for(const socket of sockets)socket.destroy();await new Promise(resolve=>proxy.close(resolve));}}
})().catch(e=>{console.error(String(e));process.exitCode=1;});
