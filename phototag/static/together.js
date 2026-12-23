/* "Look together": one photo at a time, who is who, and the stories that go with it. */
const R={on:false,stream:null,rec:null,photo:null,started:0,tick:null};
let T={ids:[],i:0,info:null,face:null,dirty:false,timer:null,folder:'*',show:'people'};
const store=(k,v)=>{try{v===undefined?0:localStorage.setItem(k,JSON.stringify(v));return JSON.parse(localStorage.getItem(k))}catch(e){return null}};
const typing=()=>/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName||'');

async function renderTogether(){
 const m=$('#main'),saved=store('together')||{};
 T.folder=saved.folder??'*';T.show=saved.show||'people';
 const folders=await api('folders');
 m.innerHTML=`<div class="tbar">
   <label>Folder <select id="tfolder"><option value="*">All photos</option>${folders.map(f=>`<option value="${esc(f.name)}">${esc(f.name||'(loose photos)')} (${f.photos})</option>`).join('')}</select></label>
   <label>Show <select id="tshow"><option value="people">Photos with people</option><option value="unnamed">Someone still unnamed</option><option value="new">Not marked done yet</option><option value="all">Every scan</option></select></label>
   <label>Helping today <input type="text" id="thelper" placeholder="e.g. Mum" value="${esc(store('helper')||'')}"></label>
   <span class="nav"><button id="tprev">← Previous</button> <span id="tpos"></span> <button id="tnext">Next →</button></span>
   <a href="/api/notes.csv" download="phototag-notes.csv">Download all notes</a>
   <button id="trec">● Start recording</button><span id="trecstate" class="meta"></span></div>
  <div id="tgrid"><div><div id="stage"></div><p class="meta" id="tcap"></p></div><div id="side"></div></div>`;
 $('#tfolder').value=T.folder;if($('#tfolder').value!==T.folder){T.folder='*';$('#tfolder').value='*'}
 $('#tshow').value=T.show;
 $('#tfolder').onchange=e=>{T.folder=e.target.value;loadList()};
 $('#tshow').onchange=e=>{T.show=e.target.value;loadList()};
 $('#thelper').oninput=e=>store('helper',e.target.value);
 $('#trec').onclick=()=>R.on?stopSession():startSession();showRec();
 $('#tprev').onclick=()=>step(-1);$('#tnext').onclick=()=>step(1);
 await loadList(saved.id)}

async function loadList(wanted){
 await flush();
 T.ids=await api(`photos?folder=${encodeURIComponent(T.folder)}&show=${T.show}`);
 T.i=Math.max(0,T.ids.indexOf(wanted));
 await loadPhoto()}
async function step(d){if(!T.ids.length)return;await flush();T.i=Math.min(T.ids.length-1,Math.max(0,T.i+d));await loadPhoto()}

async function loadPhoto(keepFace){
 const id=T.ids[T.i];
 $('#tpos').textContent=T.ids.length?`Photo ${T.i+1} of ${T.ids.length}`:'';
 if(!id){stopSession();$('#stage').innerHTML='<p>No photos match. Choose another folder or “Every scan”.</p>';$('#side').innerHTML='';$('#tcap').textContent='';return}
 const info=await api('photo-info?id='+id);T.info=info;T.dirty=false;
 store('together',{folder:T.folder,show:T.show,id});
 const open=info.faces.find(f=>!f.person);
 T.face=info.faces.some(f=>f.id===keepFace)?keepFace:(open?open.id:null);
 $('#tcap').innerHTML=`${esc(info.rel)}${info.year?` · ${info.year}`:''}${info.done?' · <strong>done ✓</strong>':''}${info.caption?`<br>Written on the scan: <em>${esc(info.caption)}</em>`:''}<br>Missed someone? Drag a box around their face.`;
 drawStage();drawSide();
 if(R.on&&R.photo!==info.id){endClip();startClip(info.id)}}

function drawStage(){
 const s=$('#stage'),info=T.info;
 s.innerHTML=`<img src="/img/${info.id}" draggable="false">`+info.faces.map((f,n)=>`<div class="box ${f.person?'named':''} ${f.id===T.face?'on':''}" data-f="${f.id}" style="left:${f.x*100}%;top:${f.y*100}%;width:${f.w*100}%;height:${f.h*100}%"><span>${n+1}${f.person?' · '+esc(f.person.name.split(' ')[0]):''}</span></div>`).join('');
 s.querySelectorAll('.box').forEach(b=>b.onclick=()=>select(+b.dataset.f));
 let start=null,ghost=null;
 const at=e=>{const r=s.getBoundingClientRect();return [Math.min(1,Math.max(0,(e.clientX-r.left)/r.width)),Math.min(1,Math.max(0,(e.clientY-r.top)/r.height))]};
 s.onmousedown=e=>{if(e.target.closest('.box'))return;start=at(e);ghost=document.createElement('div');ghost.className='box ghost';s.appendChild(ghost)};
 s.onmousemove=e=>{if(!start)return;const p=at(e);Object.assign(ghost.style,{left:Math.min(start[0],p[0])*100+'%',top:Math.min(start[1],p[1])*100+'%',width:Math.abs(p[0]-start[0])*100+'%',height:Math.abs(p[1]-start[1])*100+'%'})};
 const finish=async e=>{if(!start)return;const p=at(e),a=start;start=null;ghost.remove();
  const box=[Math.min(a[0],p[0]),Math.min(a[1],p[1]),Math.abs(p[0]-a[0]),Math.abs(p[1]-a[1])];
  if(box[2]<0.015||box[3]<0.015)return;
  await flush();const r=await post('add-face',{photo_id:info.id,box});if(r.error)alert(r.error);else loadPhoto(r.face_id)};
 s.onmouseup=finish;s.onmouseleave=finish}

function select(id){T.face=id;drawStage();drawSide()}

async function setName(faceId,personId){
 await flush();
 const r=await post('name-face',{face_id:faceId,person_id:personId});
 if(r.error){alert(r.error);return}
 T.face=null;stats();await loadPhoto()}

function chip(p,label){return `<button class="sug" data-p="${esc(p.id)}">${esc(label||p.label)}</button>`}

function drawSide(){
 const info=T.info,n=info.note,side=$('#side');
 const rows=info.faces.map((f,i)=>`<div class="who ${f.id===T.face?'on':''}" data-f="${f.id}"><b>${i+1}</b><img src="/thumb/${f.id}.jpg"><span>${f.person?`${esc(f.person.label)}`:'<em>Who is this?</em>'}</span></div>`).join('');
 const f=info.faces.find(x=>x.id===T.face);
 let editor='';
 if(f){
  const sug=f.suggestions.map(s=>chip(s.person,`${s.person.label} · looks ${Math.round(s.score*100)}% alike`)).join('');
  const words=info.file_words.map(w=>`<button class="word" data-w="${esc(w)}">${esc(w)}</button>`).join('');
  const recent=info.recent.map(p=>chip(p,p.label.replace(/ \S+-\d+$/,''))).join('');
  editor=`<div class="card editor"><input type="text" id="who" autocomplete="off" placeholder="Type a name, nickname, or WikiTree ID…">
    <div class="results" id="whores"></div>
    ${sug?`<div class="row"><span class="meta">Looks like:</span>${sug}</div>`:''}
    ${words?`<div class="row"><span class="meta">In the file name:</span>${words}</div>`:''}
    ${recent?`<div class="row"><span class="meta">Recently named:</span>${recent}</div>`:''}
    <div class="row"><button id="wlocal" title="For anyone not in the list. Photos with them are never exported.">Use this name (living or not on WikiTree)</button></div>
    <div class="row"><button id="wother">Not family</button><button id="wnot">Not a face</button>${f.person?'<button id="wclear">Clear name</button>':''}</div></div>`}
 side.innerHTML=`<h3>In this photo, left to right</h3>${rows||'<p class="meta">No faces boxed. Drag a box on the photo to add one.</p>'}${editor}
  <div class="card" id="clips"></div>
  <div class="card notes"><label>Notes and stories<textarea id="nnote" rows="5" placeholder="What is happening? Who took it? What do you remember?">${esc(n.note)}</textarea></label>
   <label>When<input type="text" id="ndate" placeholder="e.g. summer 1964" value="${esc(n.date_text)}"></label>
   <label>Where<input type="text" id="nplace" placeholder="e.g. Aberdeen, Washington" value="${esc(n.place)}"></label>
   <div class="row"><button class="primary" id="ndone">Done with this photo →</button><span class="meta" id="nsaved"></span></div></div>`;
 drawClips();
 side.querySelectorAll('.who').forEach(w=>w.onclick=()=>select(+w.dataset.f));
 side.querySelectorAll('#nnote,#ndate,#nplace').forEach(el=>{el.oninput=()=>{T.dirty=true;$('#nsaved').textContent='…';clearTimeout(T.timer);T.timer=setTimeout(flush,700)};el.onblur=flush});
 $('#ndone').onclick=async()=>{await flush(true);if(T.show==='new'||T.show==='unnamed')await loadList(T.ids[T.i+1]);else await step(1)};
 if(!f)return;
 const who=$('#who'),res=$('#whores');let t;
 const search=async()=>{const q=who.value.replace(/\bsr\b/i,'').trim();if(!q){res.innerHTML='';return}
  const ps=await api('people?q='+encodeURIComponent(q));res.innerHTML='';
  ps.forEach(p=>{const b=document.createElement('button');b.innerHTML=personBtn(p);b.onclick=()=>setName(f.id,p.id);res.appendChild(b)});
  if(!ps.length)res.innerHTML='<span class="meta">No match. Type their WikiTree ID, or use the button below to keep the name as typed.</span>';
  if(/^[^\s\d]+-\d+$/.test(q)&&!ps.some(p=>p.id.toLowerCase()===q.toLowerCase())){
   const add=document.createElement('button');add.className='primary';add.textContent=`Add ${q} from WikiTree and tag this face`;
   add.onclick=async()=>{let r=await post('add-person',{id:q});
    if(r.need_name){const name=prompt(`${q} is private, so WikiTree does not share the name. Type their name (they will be treated as living):`);if(!name)return;r=await post('add-person',{id:q,name})}
    if(r.error)alert(r.error);else setName(f.id,r.id)};
   res.appendChild(add)}};
 who.oninput=()=>{clearTimeout(t);t=setTimeout(search,150)};
 side.querySelectorAll('.editor .sug').forEach(b=>b.onclick=()=>setName(f.id,b.dataset.p));
 side.querySelectorAll('.word').forEach(b=>b.onclick=()=>{who.value=b.dataset.w;who.focus();search()});
 $('#wlocal').onclick=()=>{const name=who.value.trim()||prompt('Name:');if(name)setName(f.id,'local:'+name)};
 $('#wother').onclick=()=>setName(f.id,'!other');
 $('#wnot').onclick=()=>setName(f.id,'!ignore');
 if($('#wclear'))$('#wclear').onclick=()=>setName(f.id,null);
 if(!f.person)who.focus({preventScroll:true})}

async function flush(done){
 clearTimeout(T.timer);
 if(!T.info||!$('#nnote')||(!T.dirty&&done!==true))return;
 T.dirty=false;
 await post('note',{photo_id:T.info.id,note:$('#nnote').value,date_text:$('#ndate').value,place:$('#nplace').value,helper:store('helper')||'',done:done===true});
 if($('#nsaved'))$('#nsaved').textContent='saved'}

/* voice recording: one clip per photo while recording is on */
async function startSession(){
 if(!T.info)return;
 try{R.stream=await navigator.mediaDevices.getUserMedia({audio:true})}
 catch(e){alert('The microphone is not available. Allow it for this page in your browser, and in System Settings > Privacy & Security > Microphone.');return}
 R.on=true;startClip(T.info.id)}
function startClip(photoId){
 const type=['audio/webm;codecs=opus','audio/webm','audio/mp4'].find(t=>MediaRecorder.isTypeSupported(t))||'';
 const rec=new MediaRecorder(R.stream,type?{mimeType:type}:undefined),chunks=[],started=Date.now();
 rec.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};
 rec.onstop=async()=>{
  if(Date.now()-started<2000)return;                      /* just flipping past */
  const blob=new Blob(chunks,{type:(rec.mimeType||'audio/webm').split(';')[0]});
  try{const r=await fetch('/api/recording?photo_id='+photoId,{method:'POST',headers:{'Content-Type':blob.type},body:blob}).then(r=>r.json());
   if(r.error)throw new Error(r.error)}
  catch(e){const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=`phototag-photo-${photoId}.${blob.type.includes('mp4')?'m4a':'webm'}`;a.click();alert('The recording could not be saved to PhotoTag, so it was downloaded instead.')}
  if(T.info&&T.info.id===photoId)drawClips()};
 rec.start();R.rec=rec;R.photo=photoId;R.started=started;
 clearInterval(R.tick);R.tick=setInterval(showRec,500);showRec()}
function endClip(){if(R.rec&&R.rec.state!=='inactive')R.rec.stop();R.rec=null;R.photo=null}
function stopSession(){
 if(!R.on)return;R.on=false;endClip();clearInterval(R.tick);
 const s=R.stream;R.stream=null;setTimeout(()=>s&&s.getTracks().forEach(t=>t.stop()),300);showRec()}
function showRec(){
 const b=$('#trec');if(!b)return;const s=Math.floor((Date.now()-R.started)/1000);
 b.textContent=R.on?'■ Stop recording':'● Start recording';b.classList.toggle('recording',R.on);
 $('#trecstate').textContent=R.on?`Recording this photo ${Math.floor(s/60)}:${String(s%60).padStart(2,'0')}`:''}
async function drawClips(){
 const id=T.info.id,list=await api('recordings?photo_id='+id),el=$('#clips');
 if(!el||T.info.id!==id)return;
 el.innerHTML='<div class="meta">Voice recordings of this photo</div>'+(list.length?list.map(n=>`<div class="clip"><audio controls preload="none" src="/recording/${id}/${n}"></audio><button data-n="${n}" title="Remove">✕</button></div>`).join(''):'<div class="meta">None yet. Press “Start recording” above and talk.</div>');
 el.querySelectorAll('button').forEach(b=>b.onclick=async()=>{if(confirm('Remove this recording?')){await post('delete-recording',{photo_id:id,name:b.dataset.n});drawClips()}})}

window.addEventListener('beforeunload',e=>{if(R.on){e.preventDefault();e.returnValue=''}});
window.addEventListener('beforeunload',()=>{if(tab==='together'&&T.dirty&&$('#nnote'))navigator.sendBeacon('/api/note',new Blob([JSON.stringify({photo_id:T.info.id,note:$('#nnote').value,date_text:$('#ndate').value,place:$('#nplace').value,helper:store('helper')||''})],{type:'application/json'}))});
document.addEventListener('keydown',e=>{if(tab!=='together'||typing())return;if(e.key==='ArrowRight')step(1);if(e.key==='ArrowLeft')step(-1)});
views.together=renderTogether;
$('#t-together').onclick=()=>show('together');
go();
