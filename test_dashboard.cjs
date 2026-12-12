'use strict';
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const path = require('node:path');
const {test} = require('node:test');
const vm = require('node:vm');
const html = readFileSync(path.join(__dirname,'index.html'),'utf8');
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];

class MockElement {
  constructor(tag) {this.tagName=tag;this.children=[];this.ownText='';this.events={};this.attributes={};this.hidden=false;this.disabled=false;this.value='';this.dataset={};this.classList={toggle(){}};}
  setAttribute(k,v){this.attributes[k]=v;}
  append(...nodes){for(const n of nodes){assert.ok(n instanceof MockElement);this.children.push(n);}}
  replaceChildren(...nodes){this.children=[];this.append(...nodes);}
  addEventListener(k,h){this.events[k]=h;}
  emit(k,target=this){this.events[k]({target});}
  set textContent(s){this.ownText=String(s);this.children=[];}
  get textContent(){return this.ownText+this.children.map(c=>c.textContent).join('');}
  tags(tag){return this.children.flatMap(c=>[...(c.tagName===tag?[c]:[]),...c.tags(tag)]);}
}
const project = (id,name,url) => ({id,name,url: url || 'https://example.org/'+id, repository:'https://github.com/example/'+id, purpose:'Description'});
const catalog = {projects:[project('a','Alpha'),project('b','Beta','javascript:alert(1)'),project('c','Gamma'),project('d','Delta')],
 historical_evaluations:[{project_id:'a',date:'2026-11-20',source_url:'https://example.org/report',model:'Test model',dataset:'Recorded dataset',baseline:'Rules',metric:'Citation',value:'6/14',limitations:'Not rerun'}]};
const checks = (id,status,url='https://example.org/check')=>({id,kind:'http',status,url,detail:'Recorded evidence'});
const latest = {source:'live',schema_version:1,ran_at:'2026-12-12T10:10:00Z',run_url:'https://github.com/example/run/1',
 projects:[{id:'a',status:'pass',checks:[checks('http','pass')]},{id:'b',status:'fail',checks:[checks('http','fail')]},{id:'c',status:'unavailable',checks:[checks('http','unavailable')]}],
 regressions:[{project_id:'b', check_id:'http', severity:'high', detail:'Confirmed regression'}]};
const older = {...latest,ran_at:'2026-12-11T10:10:00Z',projects:[{id:'a',status:'pass',checks:[checks('http','pass')]}],regressions:[]};
const invalid = {...latest,source:'sample',ran_at:'2026-12-13T10:10:00Z'};
async function build(resources) {
  const ids=new Map([...html.matchAll(/\bid="([^"]+)"/g)].map(m=>[m[1],new MockElement('div')]));
  const translated=[...html.matchAll(/\bdata-t="([^"]+)"/g)].map(m=>Object.assign(new MockElement('div'),{dataset:{t:m[1]}}));
  const dom={documentElement:new MockElement('html'),getElementById:k=>ids.get(k),querySelectorAll:()=>translated,createElement:tag=>new MockElement(tag)};
  const loaded=[];
  const fetch = async (url,options)=>{loaded.push([url,options.credentials]);return {ok:Object.hasOwn(resources,url),status:404,json:async()=>resources[url]};};
  vm.runInNewContext(script,{document:dom,fetch,URL,Intl,console});
  await new Promise(resolve=>setImmediate(resolve));
  return {at:id=>ids.get(id),doc:dom,loaded};
}

test('valid reports: statuses, evidence, timeline, filtering and language',async()=>{
 const {at,doc,loaded}=await build({'./catalog.json':catalog,'./latest.json':latest,'./history.json':{runs:[invalid,older,latest]}});
 assert.deepEqual(loaded,[['./catalog.json','omit'],['./latest.json','omit'],['./history.json','omit']]);
 assert.equal(at('run-select').children.length,2);
 assert.equal(at('counts').hidden,false);
 assert.deepEqual(at('counts').children.map(c=>c.children[0].textContent),['1','1','1','1']);
 assert.match(at('reg-list').textContent,/Beta.*Alta.*Confirmed regression/);
 assert.equal(at('ai-list').tags('a')[0].href,'https://example.org/report');
 assert.match(at('ai-list').textContent,/Histórico.*Test model.*6\/14/);
 assert.ok(at('project-list').tags('a').every(a=>a.href.startsWith('https://')));
 at('status-filter').emit('change',{value:'fail'});
 assert.equal(at('project-list').children.length,1);
 assert.match(at('project-list').textContent,/Beta/);
 at('status-filter').emit('change',{value:''});
 at('project-search').emit('input',{value:'Gamma'});
 assert.equal(at('project-list').children.length,1);
 at('project-search').emit('input',{value:''});
 at('run-select').emit('change',{value:older.ran_at});
 assert.equal(at('reg-empty').hidden,false);
 assert.deepEqual(at('counts').children.map(c=>c.children[0].textContent),['1','0','0','3']);
 at('language').emit('click');
 assert.equal(doc.documentElement.lang,'en');
 assert.match(at('counts').textContent,/Passed/);
 assert.match(at('ai-list').textContent,/Historical/);
});

test('a sample is never accepted as a live run',async()=>{
 const {at}=await build({'./catalog.json':catalog,'./latest.json':invalid,'./history.json':{runs:[invalid]}});
 assert.equal(at('counts').hidden,true);
 assert.equal(at('status-filter').disabled,true);
 assert.equal(at('run-select').disabled,true);
 assert.match(at('load-status').textContent,/Nenhuma execução válida/);
 assert.match(at('project-list').textContent,/Sem execução publicada/);
 assert.equal(at('reg-list').children.length,0);
});

test('history fallback is explicitly labeled when latest cannot be loaded',async()=>{
 const {at}=await build({'./history.json':{runs:[latest]}});
 assert.match(at('load-status').textContent,/anterior registrada/);
 assert.match(at('load-status').textContent,/Catálogo indisponível/);
 assert.equal(at('counts').hidden,false);
 assert.equal(at('run-select').children.length,1);
});

test('both data files missing produces no fake projects or counts',async()=>{
 const {at}=await build({});
 assert.equal(at('counts').children.length,0);
 assert.equal(at('counts').hidden,true);
 assert.match(at('project-list').textContent,/Nenhum projeto disponível/);
 assert.match(at('ai-empty').textContent,/Nenhuma avaliação histórica/);
});
