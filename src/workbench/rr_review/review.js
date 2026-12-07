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
 const payload={schema:1,client_request_id:id,project_id:'light-novel',page_path:location.pathname,source:manifest.source,resource:Object.fromEntries(['id','sha256','mode','preview_version'].map(k=>[k,resource[k]])),description:el('description').value,expected:el('expected').value,actual:el('actual').value,steps:[el('novel-target').dataset.ref,el('steps').value].filter(Boolean).join('\n'),submitted_at:new Date().toISOString(),attachments};
 const data=new FormData();data.append('feedback',new Blob([JSON.stringify(payload)],{type:'application/json'}),'feedback.json');files.forEach((file,index)=>data.append('attachment.'+index,file,file.name));frozen={id,data};
 }
 display(await json(await fetch('/__rr/v1/feedback',{method:'POST',body:frozen.data})));
}catch(error){failure(error);}finally{el('submit').disabled=false;}});
el('recover').addEventListener('click',()=>recover().catch(failure));
el('lookup').addEventListener('click',async()=>{try{el('status').textContent='同步中';const id=el('identity').value.trim();if(!/^[A-Za-z0-9_-]{1,128}$/.test(id))throw new Error('请输入反馈编号');display(await json(await fetch('/__rr/v1/feedback/'+id)));}catch(error){failure(error);}});
fetch('/__rr/v1/manifest').then(json).then(value=>{for(const route of value.routes.resources){if(route.resource_id==='product-spec'||route.resource_id.startsWith('artifact-')){const link=document.createElement('a');link.href=route.path+'/original';link.textContent=route.resource_id==='product-spec'?'产品规格':'已明确选择的产物 '+route.resource_id;const p=document.createElement('p');p.append(link);el('artifacts').append(p);}}}).catch(()=>{el('artifacts').textContent='资源清单读取失败，请重新打开页面核对。';});

(() => {
  const byId = id => document.getElementById(id);
  function node(tag, text) {
    const element = document.createElement(tag);
    element.textContent = text;
    return element;
  }
  let books = [];
  const target = byId("novel-target");
  const list = byId("novel-list");
  const select = byId("novel-book");
  const query = byId("novel-filter");
  const reference = (book, group, id) => "LN1 " + JSON.stringify([book.id, group, id, book.revision]);
  function choose(book, group, id) {
    if (frozen) {
      byId("novel-status").textContent = "已有待核对的提交。请先查回编号，再重新打开页面。";
      return;
    }
    target.dataset.ref = reference(book, group, id);
    target.textContent = book.name + " · " + (group === "segments" ? "段落" : "问题") + " " + id +
      " · 版本 " + book.revision.slice(0, 12);
    byId("description").focus();
  }
  byId("novel-clear").onclick = () => {
    if (frozen) return;
    delete target.dataset.ref;
    target.textContent = "整页工程反馈";
  };
  function parallel(row) {
    const pair = document.createElement("div");
    pair.className = "novel-pair";
    for (const [label, value] of [["原文", row.source], ["译稿", row.draft]]) {
      const side = document.createElement("div");
      side.append(node("strong", label), node("pre", value || "暂无内容"));
      pair.append(side);
    }
    return pair;
  }
  function render(limit = 40, shown = 0, exact = null) {
    if (!shown) list.replaceChildren();
    const book = books.find(b => b.id === select.value);
    if (!book) return;
    const group = byId("novel-kind").value;
    const segments = new Map(book.segments.map(row => [row.id, row]));
    const filter = query.value.trim().toLowerCase();
    let count = 0;
    for (const row of book[group]) {
      if (exact && row !== exact) continue;
      const segment = group === "segments";
      const related = segment ? null : segments.get(row.segment_id);
      const id = segment ? row.id : row.issue_id;
      const searchable = segment
        ? ["第 " + row.chapter + " 章", id, row.source, row.draft,
           row.decision.human_approved_final === true ? "人工终审通过 · 是" : "人工终审通过 · 未确认"]
        : [row.chapter_id, row.severity, row.issue_type, row.segment_id, id, row.description, row.suggested_fix,
           related?.chapter, related?.source, related?.draft];
      if (filter && ![...searchable, row.saved.status || row.status]
        .some(value => String(value ?? "").toLowerCase().includes(filter))) continue;
      if (++count > limit || count <= shown) continue;
      const body = document.createElement("article");
      if (segment) {
        body.append(node("h3", "第 " + row.chapter + " 章 · " + id));
        body.append(parallel(row), node("p", "人工终审通过 · " +
          (row.decision.human_approved_final === true ? "是" : "未确认")));
      } else {
        body.append(node("h3", [row.severity,row.issue_type,row.segment_id].filter(Boolean).join(" · ")),
          node("pre", row.description || "暂无说明"));
        if (row.suggested_fix) body.append(node("pre", "建议修改\n" + row.suggested_fix));
        if (related) {
          const details = document.createElement("details");
          details.append(node("summary", "对照原文和译稿 · 第 " + related.chapter + " 章"));
          // Several issues may refer to a long passage. Render it only on demand.
          details.ontoggle = () => {
            if (details.open && details.childElementCount === 1) details.append(parallel(related));
          };
          body.append(details);
        } else {
          body.append(node("p", "此问题没有可对照的段落。"));
        }
      }
      body.append(node("p", "当前状态 · " + (row.saved.status || row.status || "未记录")));
      const button = node("button", segment ? "反馈这段译稿" : "反馈这个问题");
      button.onclick = () => choose(book, group, id);
      body.append(button);
      list.append(body);
    }
    if (count > limit) {
      const more = node("button", "再显示 " + Math.min(40, count - limit) + " 条");
      more.onclick = () => {
        more.remove();
        render(limit + 40, limit);
        const next = list.children[limit];
        next.tabIndex = -1;
        next.focus();
      };
      list.append(more);
    }
    byId("novel-status").textContent = book.language_direction + " · 已显示 " + Math.min(count, limit) +
      " 条 · 匹配 " + count + " / " +
      book[group].length + " 条 · 版本 " + book.revision.slice(0,12);
  }
  const shelf = byId("novel-shelf"), status = byId("novel-status");
  let pending;
  const browse = byId("novel-browse"), kind = byId("novel-kind");
  async function digest(value) {
    const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
    return Array.from(new Uint8Array(bytes), b => b.toString(16).padStart(2,"0")).join("");
  }
  async function findUnique(rows, key, expected, signal) {
    let found;
    for (let i=0; i<rows.length; i+=64) {
      signal.throwIfAborted();
      const batch = rows.slice(i,i+64);
      const keys = await Promise.all(batch.map(row => digest(key(row))));
      for (const [j, value] of keys.entries()) {
        if (value !== expected) continue;
        if (found) throw Error("ambiguous");
        found = batch[j];
      }
    }
    return found;
  }
  async function openReference(match) {
    pending?.abort();
    const controller = pending = new AbortController();
    const signal = AbortSignal.any([controller.signal,AbortSignal.timeout(30000)]);
    const current = () => pending === controller && location.hash === match?.[0];
    books = [];
    select.replaceChildren();
    list.replaceChildren();
    status.textContent = "正在核对提交时的作品版本和条目…";
    byId("novel-refresh").disabled = false;
    const read = async path => (await json(await fetch(path,{cache:"no-store",redirect:"error",signal}))).books;
    try {
      if (!match) throw Error("invalid link");
      const [,bookHash,group,rowHash] = match;
      const byBook = rows => findUnique(rows,b => b.id,bookHash,signal);
      let book = await byBook(await read("/api/novel/review"));
      const historical = !book;
      if (historical) {
        const entry = await byBook(await read("/api/novel/history"));
        if (!entry || !/^[A-Za-z0-9_-]{1,128}$/.test(entry.id)) throw Error("missing");
        const rows = await read("/api/novel/history?book="+entry.id);
        if (rows.length !== 1 || rows[0].id !== entry.id) throw Error("changed");
        book = rows[0];
      }
      const item = await findUnique(book[group], row =>
        reference(book,group,group==="segments" ? row.id : row.issue_id),rowHash,signal);
      signal.throwIfAborted();
      if (!current()) return;
      if (!item) throw Error("changed");
      books = [book];
      shelf.value = historical ? "history" : "daily";
      select.add(new Option(book.name,book.id));
      kind.value = group;
      render(1,0,item);
      status.textContent = "已找到提交时的同版条目 · 作品版本 " + book.revision.slice(0,12) +
        "。查看不会更改下方反馈对象。";
    } catch {
      if (pending !== controller || match && !current()) return;
      books = [];
      list.replaceChildren();
      status.textContent = "无法核对原条目。作品可能已更新，或链接、连接暂不可用。请刷新或返回书目。";
    }
  }
  async function load(index) {
    pending?.abort();
    const controller = pending = new AbortController();
    const history = shelf.value === "history";
    const previous = select.value;
    const route = history ? "/api/novel/history" : "/api/novel/review";
    const button = byId("novel-refresh");
    books = [];
    if (index) select.replaceChildren();
    list.replaceChildren();
    button.disabled = true;
    status.textContent = "正在核对 Linux 当前作品…";
    try {
      if (!index && !previous) {
        status.textContent = "请选择历史作品。";
        return;
      }
      const response = await fetch(index ? route : route + "?book=" + encodeURIComponent(previous),
        {cache:"no-store",redirect:"error",signal:AbortSignal.any([controller.signal,AbortSignal.timeout(30000)])});
      const result = await json(response);
      if (controller !== pending) return;
      if (index) {
        if (history) select.add(new Option("请选择历史作品", ""));
        for (const book of result.books) select.add(new Option(book.name, book.id));
        if (!result.books.length) {
          status.textContent = history ? "暂无历史作品。" : "日常书目暂无作品。";
          return;
        }
        if (result.books.some(b => b.id === previous)) select.value = previous;
        if (history) {
          if (select.value) return load(false);
          status.textContent = "共 " + result.books.length + " 部历史作品，请选择一部。";
          return;
        }
      } else if (result.books.length !== 1 || result.books[0].id !== previous || select.value !== previous) {
        throw Error("selection changed");
      }
      books = result.books;
      render();
    } catch {
      if (controller !== pending) return;
      books = [];
      list.replaceChildren();
      status.textContent = "暂时无法核对作品。请刷新书目，已有反馈输入会保留。";
    } finally {
      if (controller === pending) button.disabled = false;
    }
  }
  select.onchange = () => shelf.value === "history" ? load(false) : render();
  byId("novel-kind").onchange = query.oninput = () => render();
  shelf.onchange = () => { query.value = ""; load(true); };
  function openPage() {
    const pinned = location.hash.startsWith("#ln1=");
    browse.hidden = !pinned;
    for (const input of [shelf,select,kind,query]) input.disabled = pinned;
    if (!pinned) return load(true);
    query.value = "";
    openReference(/^#ln1=([a-f0-9]{64})\.(segments|issues)\.([a-f0-9]{64})$/.exec(location.hash));
  }
  browse.onclick = () => { location.hash = ""; };
  byId("novel-refresh").onclick = openPage;
  window.addEventListener("hashchange",openPage);
  openPage();
})();
