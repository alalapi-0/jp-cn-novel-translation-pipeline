'use strict';
const el = id => document.getElementById(id);
const states = {pending:'待Agent读取',agent_read:'Agent已读',processed:'已处理'};
let frozen = null;
const hex = async bytes => Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),x=>x.toString(16).padStart(2,'0')).join('');
const json = async response => {if(!response.ok)throw new Error('请求未被确认（'+response.status+'）');return response.json();};
function display(value){el('identity').value=value.feedback_id;el('status').textContent=states[value.state]||'失败待核';el('result').textContent=value.result?.description||('编号：'+value.feedback_id+'\n版本：'+value.revision+'\n'+value.payload.description);}
async function recover(){if(!frozen)throw new Error('本页没有待核对提交，请按已有编号查询。');const response=await fetch('/__rr/v1/feedback/by-request/'+frozen.id);if(response.status===404){el('status').textContent='未同步：项目未保存该请求，可用原载荷再提交';return false;}display(await json(response));return true;}
function failure(error){el('status').textContent='失败待核：'+error.message;el('result').textContent='请核对原请求或已有反馈编号；不会自动重发。';}
el('feedback').addEventListener('submit',async event=>{event.preventDefault();el('submit').disabled=true;el('status').textContent='同步中';try{
 if(frozen){if(await recover())return;}else{
 const files=Array.from(el('files').files);if(files.length>2||files.some(f=>f.size>1048576||!f.size))throw new Error('附件数量或大小超限');
 const manifest=await json(await fetch('/__rr/v1/manifest'));const resource=manifest.resources.find(x=>x.id==='review-page');const id=crypto.randomUUID();
 const attachments=await Promise.all(files.map(async(file,index)=>({attachment_id:'attachment_'+index,size:file.size,sha256:await hex(await file.arrayBuffer())})));
 const payload={schema:1,client_request_id:id,project_id:'light-novel',page_path:location.pathname,source:manifest.source,resource:Object.fromEntries(['id','sha256','mode','preview_version'].map(k=>[k,resource[k]])),description:el('description').value,expected:el('expected').value,actual:el('actual').value,steps:el('steps').value,submitted_at:new Date().toISOString(),attachments};
 const data=new FormData();data.append('feedback',new Blob([JSON.stringify(payload)],{type:'application/json'}),'feedback.json');files.forEach((file,index)=>data.append('attachment.'+index,file,file.name));frozen={id,data};
 }
 display(await json(await fetch('/__rr/v1/feedback',{method:'POST',body:frozen.data})));
}catch(error){failure(error);}finally{el('submit').disabled=false;}});
el('recover').addEventListener('click',()=>recover().catch(failure));
el('lookup').addEventListener('click',async()=>{try{el('status').textContent='同步中';const id=el('identity').value.trim();if(!/^[A-Za-z0-9_-]{1,128}$/.test(id))throw new Error('请输入反馈编号');display(await json(await fetch('/__rr/v1/feedback/'+id)));}catch(error){failure(error);}});
fetch('/__rr/v1/manifest').then(json).then(value=>{for(const route of value.routes.resources){if(route.resource_id==='product-spec'||route.resource_id.startsWith('artifact-')){const link=document.createElement('a');link.href=route.path+'/original';link.textContent=route.resource_id==='product-spec'?'产品规格':'已明确选择的产物 '+route.resource_id;const p=document.createElement('p');p.append(link);el('artifacts').append(p);}}}).catch(()=>{el('artifacts').textContent='资源清单读取失败，请重新打开页面核对。';});
