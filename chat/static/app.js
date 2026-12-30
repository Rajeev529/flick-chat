const $=s=>document.querySelector(s),$$=s=>document.querySelectorAll(s),LS=localStorage,TTL=3*864e5;   /* guest session = 3 days, same as the server-side guest account */
const BAN=/(https?:|www\.|\.(com|in|org|net|io)\b|\bt\.me|\bwa\.me|\bx\.com|@\w+|\b(insta(gram)?|ig|snap(chat)?|telegram|whatsapp|discord|facebook|fb|twitter|onlyfans)\b)/i;
const NAMES=["Nova","Pixel","Echo","Zen","Maple","Orbit","Sky","Ember"],REACTS=["heart","like","laugh","wow","sad","fire"];
const COUNTRY={IN:"India",US:"the United States",UK:"the United Kingdom",CA:"Canada",AU:"Australia"};
const MIN=window.__MIN||60000,KEEP=window.__KEEP||1800000;   /* __MIN / __KEEP only exist so tests can fast-forward time */
const esc=s=>String(s).replace(/[&<>"']/g,c=>"&#"+c.charCodeAt(0)+";");
const ic=(n,c="")=>`<svg class="i ${c}" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const api=(u,b)=>fetch(u,{method:b?"POST":"GET",headers:{"Content-Type":"application/json","X-CSRFToken":(document.cookie.match(/csrftoken=([^;]+)/)||[])[1]||""},body:b?JSON.stringify(b):undefined}).then(r=>r.json());
let ws,mode,gender="Male",me=null,imgs={},imgCards={},pendingImgs=[],acct={auth:false},sound=LS.fc_sound!=="0",live=false,tr=[],curP=null,peer="",ns=null,skipT=0;
let dmT=0,dmOpen="",dmWith="",dmTT=0,dmStop=0,dmSent=0,connectedAt=0,mileT=0,mileI=0,seq=0,seenPending=0,typStop=0,typSent=0,tbT=0,typers={},ctxT=null,FD=null;
const cnt={fr:0,msg:0,acc:0},drawer=$("#drawer"),baseTitle=document.title;

/* ---------- helpers ---------- */
function toast(t,k){const e=$("#toast");e.className=k||"";e.innerHTML=(k=="ok"?ic("check"):"")+"<span></span>";e.lastChild.textContent=t;e.style.display="block";clearTimeout(toast.t);toast.t=setTimeout(()=>e.style.display="none",k=="ok"?3800:2600)}
function session(){try{const s=JSON.parse(LS.fc_guest_session||"null");if(s&&s.expires_at>Date.now())return s}catch(e){}
 ["fc_guest_session","fc_history","fc_saved"].forEach(k=>LS.removeItem(k));return null}
me=session();
const clock=ts=>new Date(ts||Date.now()).toLocaleTimeString([],{hour:"numeric",minute:"2-digit"});
const avUrl=a=>a?"/static/"+a:"";
const ava=p=>p&&p.avatar?`<img class="mini" src="${avUrl(p.avatar)}" alt="">`:`<span class="mini">${esc(((p&&p.name)||"?")[0]).toUpperCase()}</span>`;
const selfP=()=>({name:me.name,avatar:me.avatar,gender:me.gender,identity:me.identity||"",country:me.country,want:acct.interested_in||"All",user:acct.auth?acct.name:"",vip:!!acct.vip,guest:!!acct.guest,self:true});
const newGid=()=>[...crypto.getRandomValues(new Uint8Array(8))].map(b=>b.toString(16).padStart(2,"0")).join("");

/* ---------- theme / sound ---------- */
function setTheme(t){document.documentElement.dataset.theme=t;LS.fc_theme=t;const i=ic(t=="day"?"moon":"sun");$("#theme").innerHTML=i;$("#dtheme").innerHTML=i+(t=="day"?"Night mode":"Day mode")}
const flip=()=>setTheme(document.documentElement.dataset.theme=="day"?"night":"day");
setTheme(LS.fc_theme||"night");$("#theme").onclick=flip;$("#dtheme").onclick=flip;
const setSound=()=>$("#dsound").innerHTML=ic(sound?"bell":"bell-off")+(sound?"Sound":"Muted");
$("#dsound").onclick=()=>{sound=!sound;LS.fc_sound=sound?"1":"0";setSound()};setSound();
function beep(){if(!sound)return;try{const a=new AudioContext(),o=a.createOscillator();o.connect(a.destination);o.frequency.value=660;o.start();o.stop(a.currentTime+.15)}catch(e){}}
fetch("/api/online/").then(r=>r.json()).then(j=>$("#cnt").textContent="Online: "+j.online);

/* ---------- onboarding ---------- */
const closeOnb=()=>$("#onb").classList.remove("on"),closeP=()=>$("#pcard").classList.remove("on");
$$("[data-mode]").forEach(b=>b.onclick=()=>{mode=b.dataset.mode;me?start():$("#onb").classList.add("on")});
$("#startchat").onclick=()=>{mode="random";me?start():$("#onb").classList.add("on")};
$$(".mode").forEach(c=>c.onclick=e=>{if(!e.target.closest("button"))c.querySelector("[data-mode]").click()});
$("#oclose").onclick=closeOnb;$("#onb").onclick=e=>{if(e.target.id=="onb")closeOnb()};$("#pcard").onclick=e=>{if(e.target.id=="pcard")closeP()};
$$("[data-g]").forEach(b=>b.onclick=()=>{gender=b.dataset.g;$$("[data-g]").forEach(x=>x.classList.toggle("sel",x==b))});
$$("[data-w]").forEach(b=>b.onclick=()=>{const v=b.dataset.w;if(v!="All"&&!acct.vip)return toast("VIP feature: open the VIP panel to get a plan");
 api("/api/filter/",{v}).then(a=>a.error?toast(a.error):refresh(a))});
$("#rnd").onclick=()=>$("#nm").value=NAMES[Math.random()*NAMES.length|0]+(Math.random()*900+100|0);
$("#go").onclick=()=>{const name=$("#nm").value.trim();
 if(!name||!$("#age").value||!$("#tos").checked)return toast("Add a name, your age and accept the terms");
 me={gid:newGid(),name,identity:$("#idn").value,gender,age:$("#age").value,country:$("#cty").value,created_at:Date.now(),expires_at:Date.now()+TTL};
 LS.fc_guest_session=JSON.stringify(me);closeOnb();
 const tk=document.querySelector("[name=cf-turnstile-response]");
 tk?api("/api/human/",{token:tk.value}).then(r=>r.ok?start():(toast("Verification failed"),location.reload())):start()};

/* ---------- feed: one message list engine for random, global, inbox and full-screen personal chat ---------- */
const mkFeed=(log,jump)=>({log,jump,unseen:0,msgs:{},rep:null,replyEl:null});
const F1=mkFeed($("#log"),$("#jump"));F1.replyEl=$("#reply");
const state=k=>$("#chat").classList.toggle("searching",k=="search");
const atBottom=F=>F.log.scrollHeight-F.log.scrollTop-F.log.clientHeight<80;
const showJump=F=>{F.jump.innerHTML=ic("arrow-down")+F.unseen+" new message"+(F.unseen>1?"s":"");F.jump.hidden=false};
function toBottom(F){F.log.scrollTop=F.log.scrollHeight;F.unseen=0;F.jump.hidden=true;if(F===F1)flushSeen()}
function flushSeen(){if(mode=="random"&&live&&seenPending&&!document.hidden&&atBottom(F1)){ws.send(JSON.stringify({t:"seen",upto:seenPending}));seenPending=0}}
F1.log.onscroll=()=>{if(atBottom(F1)){F1.unseen=0;F1.jump.hidden=true;flushSeen()}};
document.addEventListener("visibilitychange",flushSeen);F1.jump.onclick=()=>toBottom(F1);
function pav(a){const i=$("#pav");i.src=avUrl(a);i.style.visibility=a?"visible":"hidden"}
function add(t,c="",o={},F=F1){const l=F.log,stick=c=="me"||atBottom(F),d=document.createElement("div"),tb=l.querySelector("#tbub"),put=el=>tb?l.insertBefore(el,tb):l.append(el);d.className="m "+c;
 if(c=="sys"){d.innerHTML=ic(o.icon||"spark")+"<span></span>";d.lastChild.textContent=t;d.dataset.ts=o.ts||Date.now();put(d);if(stick)toBottom(F);return d}
 const rows=l.querySelectorAll(".r:not(#tbub)"),prev=rows[rows.length-1],ts=o.ts||Date.now(),key=c=="me"?"me":((o.p&&o.p.pid)||o.n||"them");
 const cont=!!prev&&prev.dataset.key==key&&ts-(+prev.dataset.ts)<120000;
 const r=document.createElement("div"),w=document.createElement("div");r.className="r "+(c=="me"?"me":"them")+(cont?" cont":"");r.dataset.ts=ts;r.dataset.key=key;if(o.id)r.dataset.mid=o.id;if(o.seq)r.dataset.seq=o.seq;w.className="w";
 if(o.el)d.append(o.el);else if(o.h)d.innerHTML=o.h;else d.textContent=t;
 if(o.photo)d.classList.add("photo");
 if(o.re){const q=document.createElement("div");q.className="quote";q.innerHTML="<b></b><span></span>";q.firstChild.textContent=o.re.name;q.lastChild.textContent=o.re.text;q.onclick=e=>{e.stopPropagation();jumpTo(F,o.re.id)};d.prepend(q)}
 if(o.id&&!o.el&&!o.h){d.dataset.mid=o.id;F.msgs[o.id]={text:t,who:o.who||"",rx:{}}}
 if(o.a){if(cont){const s=document.createElement("span");s.className="sp";r.append(s)}else{const i=document.createElement("img");i.className="av3";i.src=avUrl(o.a);i.alt="";i.width=i.height=28;r.append(i)}}
 r._p=o.p||null;r.onclick=e=>{if(e.target.closest(".av3,.nm")&&r._p)openProfile(r._p)};
 if(o.n&&!cont){const n=document.createElement("small");n.className="nm";n.textContent=o.n;w.append(n)}
 if(o.time||o.tick){const tm=document.createElement("small");tm.className="t";if(o.time)tm.textContent=clock(ts);
  if(o.tick){const k=document.createElement("span");k.className="tk";k.innerHTML=o.seen?ic("checks","tick seen"):ic("check","tick");if(o.seen)k.dataset.s=1;tm.append(k)}d.append(tm)}
 w.append(d);r.append(w);put(r);
 if(stick)toBottom(F);else{F.unseen++;showJump(F)}
 return d}
const jumpTo=(F,id)=>{const r=F.log.querySelector('.r[data-mid="'+id+'"]');if(r){r.scrollIntoView({block:"center",behavior:"smooth"});r.classList.add("hl");setTimeout(()=>r.classList.remove("hl"),1000)}};
function tbub(on,p){let b=$("#tbub");if(!on){b&&b.remove();return}if(b)return;const stick=atBottom(F1);b=document.createElement("div");b.id="tbub";b.className="r them";
 b.innerHTML=(p&&p.avatar?`<img class="av3" src="${avUrl(p.avatar)}" alt="">`:"")+'<div class="w"><div class="m typ"><i></i><i></i><i></i></div></div>';F1.log.append(b);if(stick)toBottom(F1)}
function renderTypers(){const now=Date.now();Object.keys(typers).forEach(k=>{if(typers[k].exp<now)delete typers[k]});
 const n=Object.values(typers).map(x=>x.name),b=$("#typing");b.hidden=!n.length;b.textContent=n.length?(n.length<3?n.join(", ")+(n.length>1?" are":" is")+" typing…":n.length+" people are typing…"):""}
setInterval(renderTypers,1000);
function typingOut(){if(!live)return;const n=Date.now();if(n-typSent>2500){ws.send('{"t":"typing","on":true}');typSent=n}clearTimeout(typStop);typStop=setTimeout(stopTyping,3000)}
function stopTyping(){clearTimeout(typStop);if(typSent&&ws&&ws.readyState==1&&live)ws.send('{"t":"typing","on":false}');typSent=0}
/* keep only the last 30 minutes of chat on screen and in memory (random + global) */
setInterval(()=>{const cut=Date.now()-KEEP;F1.log.querySelectorAll("[data-ts]").forEach(e=>{if(+e.dataset.ts<cut)e.remove()});tr=tr.filter(x=>x.ts>cut)},Math.min(60000,Math.max(300,KEEP/30)));

/* ---------- reply + reactions (right-click or long-press a message) ---------- */
function closeCtx(){$("#ctx").hidden=true;ctxT=null}
function openCtx(F,r,x,y){const m=F.msgs[r.dataset.mid];if(!m)return;ctxT={F,r};const c=$("#ctx"),bar=c.querySelector(".rxbar");
 bar.innerHTML=REACTS.map(k=>`<button data-k="${k}" aria-label="${k}">${ic(k)}</button>`).join("");c.hidden=false;
 const w=c.offsetWidth,h=c.offsetHeight;c.style.left=Math.max(8,Math.min(x,innerWidth-w-8))+"px";c.style.top=Math.max(8,Math.min(y,innerHeight-h-8))+"px";
 bar.querySelectorAll("button").forEach(b=>b.onclick=()=>{closeCtx();react(F,r.dataset.mid,b.dataset.k)})}
$("#ctx").querySelectorAll("[data-a]").forEach(b=>b.onclick=()=>{const t=ctxT;closeCtx();if(!t)return;
 if(b.dataset.a=="reply")setReply(t.F,t.r);else navigator.clipboard&&navigator.clipboard.writeText(t.F.msgs[t.r.dataset.mid].text).then(()=>toast("Copied"))});
document.addEventListener("click",e=>{if(!e.target.closest("#ctx"))closeCtx()});
function bindMsgMenu(F){let tm=0,sx=0,sy=0;const l=F.log;
 l.addEventListener("contextmenu",e=>{const m=e.target.closest(".m[data-mid]");if(m){e.preventDefault();openCtx(F,m.closest(".r"),e.clientX,e.clientY)}});
 l.addEventListener("touchstart",e=>{const m=e.target.closest(".m[data-mid]");if(!m)return;const t=e.touches[0];sx=t.clientX;sy=t.clientY;tm=setTimeout(()=>openCtx(F,m.closest(".r"),sx,sy),450)},{passive:true});
 l.addEventListener("touchmove",e=>{const t=e.touches[0];if(Math.abs(t.clientX-sx)>8||Math.abs(t.clientY-sy)>8)clearTimeout(tm)},{passive:true});
 ["touchend","touchcancel"].forEach(v=>l.addEventListener(v,()=>clearTimeout(tm)));l.addEventListener("scroll",closeCtx,{passive:true})}
bindMsgMenu(F1);
function renderRx(F,id){const r=F.log.querySelector('.r[data-mid="'+id+'"]'),m=F.msgs[id];if(!r||!m)return;const old=r.querySelector(".rx");old&&old.remove();
 const by={};Object.entries(m.rx).forEach(([w,k])=>{(by[k]=by[k]||[]).push(w)});const keys=REACTS.filter(k=>by[k]);if(!keys.length)return;
 const box=document.createElement("div");box.className="rx";
 keys.forEach(k=>{const b=document.createElement("button");b.className="rxp"+(by[k].includes("me")?" mine":"");b.dataset.k=k;b.innerHTML=ic(k)+by[k].length;b.onclick=()=>react(F,id,k);box.append(b)});r.querySelector(".w").append(box)}
function setRx(F,id,who,k){const m=F.msgs[id];if(!m)return;if(k)m.rx[who]=k;else delete m.rx[who];renderRx(F,id)}
function react(F,id,k){const m=F.msgs[id];if(!m)return;const nk=m.rx.me===k?null:k;setRx(F,id,"me",nk);
 if(F===F1)ws&&ws.readyState==1&&ws.send(JSON.stringify({t:"react",id,k:nk}));else api("/api/dm/react/",{username:dmWith,id,k:nk})}
function drawReply(F){const e=F.replyEl;if(!F.rep){e.hidden=true;e.innerHTML="";return}e.hidden=false;
 e.innerHTML=`<div><b></b><span></span></div><button class="ib flat" aria-label="Cancel reply">${ic("x")}</button>`;e.querySelector("b").textContent="Replying to "+F.rep.name;e.querySelector("span").textContent=F.rep.text;e.querySelector("button").onclick=()=>{F.rep=null;drawReply(F)}}
function setReply(F,r){const m=F.msgs[r.dataset.mid];if(!m)return;F.rep={id:r.dataset.mid,name:m.who||"",text:m.text.slice(0,120)};drawReply(F);(F===F1?$("#msg"):$("#dmi")).focus()}

/* ---------- connected-time milestones: 10, 30, 40, 60, 70 ... minutes ---------- */
const nextMile=i=>{let t=0;for(let k=0;k<=i;k++)t+=k%2?20:10;return t};
const fmt=m=>m<60?m+" minutes":Math.floor(m/60)+(m>=120?" hours":" hour")+(m%60?" "+m%60+" min":"");
const LINES=[f=>`You've been connected for ${f}. Nice start, keep it going!`,f=>`${f} in. Your bonding looks good together.`,f=>`${f} and still chatting. Someone is charming.`,f=>`${f} together. This could turn into a real friendship.`,f=>`${f} and counting. You two clearly click.`];
function stopMile(){clearInterval(mileT);$("#mile").classList.remove("on")}
function startMile(){stopMile();connectedAt=Date.now();mileI=0;mileT=setInterval(()=>{const e=(Date.now()-connectedAt)/MIN;while(e>=nextMile(mileI)){fireMile(nextMile(mileI),mileI);mileI++}},Math.min(10000,Math.max(100,MIN/3)))}
function fireMile(m,i){const t=LINES[i%LINES.length](fmt(m)),p=$("#mile");p.innerHTML=ic("heart")+"<span></span>";p.lastChild.textContent=t;p.classList.add("on");
 clearTimeout(fireMile.t);fireMile.t=setTimeout(()=>p.classList.remove("on"),6000);add(t,"sys",{icon:"heart"})}

/* ---------- profile card ---------- */
function renderProfile(p){let act="";
 if(!p.self){act+=p.friend?`<span class="badge b-green">${ic("check")}Friends</span><button class="btn" id="pf-msg">${ic("chat")}Message</button>`
   :(p.user&&acct.auth?`<button class="btn" id="pf-add">${ic("user-plus")}Add friend</button>`:`<button class="btn" id="pf-add" disabled>${ic("user-plus")}Add friend</button><p class="note" id="pf-note">${p.user?"Log in to add friends.":"This user can't be added right now."}</p>`);
  if(p.pid)act+=`<button class="btn dark" id="pf-block">${ic("ban")}Block</button>`}
 const row=(k,v)=>`<div class="item kv"><span class="mut">${k}</span><b>${esc(v)}</b></div>`;
 $("#pbody").innerHTML=`<div class="sh"><span></span><button class="ib flat" id="pcx" aria-label="Close">${ic("x")}</button></div>
  <div class="pc-top">${p.avatar?`<img class="pc-av" src="${avUrl(p.avatar)}" alt="">`:ava(p)}<h2>${esc(p.name||"")}</h2><div class="row" style="justify-content:center">${p.vip?'<span class="badge vip">VIP</span>':""}${p.guest?'<span class="badge">Guest</span>':""}</div></div>
  <div class="list">${row("Username",p.user||"Guest")}${row("Gender",p.gender||"Not shared")}${row("Interested in",p.want||"All")}${row("Identity",p.identity||"Not shared")}${row("Country",p.country||"Not shared")}</div><div id="pf-acts">${act}</div>`;
 $("#pcx").onclick=closeP;const a=$("#pf-add"),m=$("#pf-msg"),b=$("#pf-block");
 if(a&&!a.disabled)a.onclick=()=>api("/api/friend/",{username:p.user}).then(r=>{if(r.error)return toast(r.error);closeP();toast("Friend request sent to "+p.user,"ok")});
 if(m)m.onclick=()=>{closeP();openThread(p.user,true)};
 if(b)b.onclick=()=>api("/api/block/",{pid:p.pid,name:p.name,gid:me&&me.gid}).then(r=>{if(r.error)return toast(r.error);closeP();toast("Blocked "+p.name);if(curP&&curP.pid==p.pid&&mode=="random"&&live)ws.send('{"t":"find"}')})}
function openProfile(p){if(!p)return;$("#pcard").classList.add("on");renderProfile(p);
 if(p.user&&acct.auth&&!p.self)api("/api/profile/?u="+encodeURIComponent(p.user)).then(r=>{if(!r.error&&$("#pcard").classList.contains("on"))renderProfile({...p,...r})})}
const openByUser=u=>api("/api/profile/?u="+encodeURIComponent(u)).then(r=>r.error?toast(r.error):openProfile(r));
$("#pav").onclick=$("#title").onclick=()=>{if(mode=="random"&&curP)openProfile(curP)};

/* ---------- chat screen (random + global) ---------- */
function start(){const aP=new Promise(ok=>meP.then(()=>acct.auth?ok():api("/api/guest/",{name:me.name,gender:me.gender,country:me.country,identity:me.identity||""}).then(a=>{refresh(a);ok()})));
 aP.then(()=>{if(!me.gid)me.gid=newGid();return me.avatar!==undefined?{avatar:me.avatar}:api("/api/avatar/?g="+me.gender)}).then(r=>{me.avatar=r.avatar||"";LS.fc_guest_session=JSON.stringify(me);boot()})}
function boot(){document.body.classList.add("chatting");$("#home").style.display="none";$("#chat").classList.add("on","searching");$("#chat").classList.toggle("g",mode=="global");
 $("#ftitle").textContent=mode=="global"?"Joining the room…":"Looking for a match…";live=false;F1.log.innerHTML="";F1.msgs={};F1.rep=null;drawReply(F1);seq=0;
 ws=new WebSocket((location.protocol=="https:"?"wss://":"ws://")+location.host+"/ws/chat/");
 ws.onopen=()=>ws.send(JSON.stringify({t:"join",mode,name:me.name,gender:me.gender,country:me.country,identity:me.identity||"",avatar:me.avatar||"",gid:me.gid}));
 ws.onclose=()=>{state("chat");add("Disconnected. Reload to reconnect.","sys")};
 ws.onmessage=e=>{const d=JSON.parse(e.data),t=d.t;if(d.avatar!==undefined&&(t=="searching"||t=="joined")&&d.avatar!=me.avatar){me.avatar=d.avatar;LS.fc_guest_session=JSON.stringify(me)}   /* server is the source of truth for your random avatar */
  const g=mode=="global"?d.name:"",pt=d.ts?d.ts*1000:Date.now();
  if(t=="searching"){live=false;stopMile();tbub(false);state("search");F1.log.innerHTML="";F1.msgs={};F1.jump.hidden=true}
  else if(t=="matched"){live=true;state("chat");const p=d.partner,f=p.gender=="Female",pg=$("#pg");curP=p;tr=[];peer=p.name;seenPending=0;F1.msgs={};F1.rep=null;drawReply(F1);
   $("#title").textContent=p.name;$("#pcc").textContent=p.country;pg.className="bdg"+(f?" f":"");pg.innerHTML=ic(f?"female":"male")+(f?"Female":"Male");pg.style.display="";pav(p.avatar);
   F1.log.innerHTML="";add("Stranger connected from "+(COUNTRY[p.country]||"somewhere"),"sys");remember(p);beep();$(".open").style.display="flex";
   $("#ptime").textContent="Connected at "+clock();startMile();$("#fr").style.display=p.user&&acct.auth?"":"none";$("#fr").dataset.u=p.user||""}
  else if(t=="joined"){live=true;state("chat");$("#title").textContent="Global chat";$("#pcc").textContent="";add("Welcome to the global room","sys")}
  else if(t=="history"){F1.log.innerHTML="";F1.msgs={};add("Earlier in the room (last 30 minutes)","sys",{icon:"clock",ts:Date.now()-KEEP+1});
   d.items.forEach(m=>add(m.text,"",{a:m.avatar,n:m.name,p:m.p,ts:m.ts*1000,time:true,id:m.id,re:m.re,who:m.name}));add("Welcome to the global room","sys")}
  else if(t=="partner_left"){live=false;stopMile();tbub(false);ws.send('{"t":"find"}')}
  else if(t=="msg"){if(mode=="random")tbub(false);delete typers[(d.p||{}).pid];renderTypers();
   add(d.text,"",{a:d.avatar,n:g,p:d.p,ts:pt,time:mode=="global",id:d.id,seq:d.n,re:d.re,who:d.name});tr.push({w:"them",t:d.text,ts:Date.now()});$(".open").style.display="none";if(d.n){seenPending=d.n;flushSeen()}}
  else if(t=="img"){const c=photoCard(d.data,false),bub=add("","",{a:d.avatar,n:g,p:d.p,ts:pt,el:c,photo:true});imgs[d.id]=d.data;imgCards[d.id]=c;bub.style.cursor="pointer";bub.onclick=()=>view(d.id,c,bub)}
  else if(t=="react"){setRx(F1,d.id,d.pid,d.k)}
  else if(t=="opened"){const c=imgCards[d.id];if(c)phOpened(c,"Opened")}
  else if(t=="typing"){if(mode=="random"){tbub(d.on,curP);clearTimeout(tbT);if(d.on)tbT=setTimeout(()=>tbub(false),4000)}
   else{if(d.on)typers[d.pid]={name:d.name,exp:Date.now()+4000};else delete typers[d.pid];renderTypers()}}
  else if(t=="seen"){F1.log.querySelectorAll(".r.me").forEach(r=>{const k=r.querySelector(".tk");if(k&&+r.dataset.seq<=d.upto&&!k.dataset.s){k.dataset.s=1;k.innerHTML=ic("checks","tick seen")}})}
  else if(t=="img_ok"){const c=photoCard(pendingImgs.shift()||"",true);add("","me",{a:me.avatar,p:selfP(),el:c,photo:true});imgCards[d.id]=c;if(d.left!=null)toast("Photo sent. "+d.left+" free photo"+(d.left==1?"":"s")+" left today")}
  else if(t=="img_limit"){pendingImgs.shift();toast("Free accounts can send 2 photos per day. Get VIP for unlimited photos.")}
  else if(t=="reported")toast("Reported. Thanks for keeping FlickChat safe.");
  else if(t=="banned")add("You are banned from FlickChat.","sys");
  else if(t=="denied"){LS.removeItem("fc_guest_session");add("Please complete the verification and reload.","sys")}
  else if(t=="blocked")toast("Links, social handles and platform names aren't allowed")}}
function remember(p){let h=JSON.parse(LS.fc_history||"[]");h.push({name:p.name,avatar:p.avatar,gender:p.gender,identity:p.identity,country:p.country,want:p.want,user:p.user,pid:p.pid,vip:p.vip,guest:p.guest});LS.fc_history=JSON.stringify(h.slice(-4))}
/* tall "view once" photo card: blurred preview, glowing orb, one-time chip */
function photoCard(src,mine){const c=document.createElement("div"),i=document.createElement("img");c.className="ph";i.className="bg";i.alt="";i.src=src;
 c.innerHTML=`<div class="core"><span class="orb">${ic("eye")}</span><b>${mine?"Photo sent":"Tap to view photo"}</b><small>${mine?"Waiting to be opened":"1-time view"}</small></div><span class="chip">${ic("lock")}View once</span>`;c.prepend(i);return c}
function phOpened(c,label){c.className="ph opened";c.innerHTML=`<div class="core"><span class="orb">${ic("eye-off")}</span><b></b></div>`;c.querySelector("b").textContent=label}
function view(id,card,bub){if(!imgs[id])return;const v=$("#viewer");v.querySelector("img").src=imgs[id];v.classList.add("on");
 const done=()=>{v.classList.remove("on");v.querySelector("img").removeAttribute("src");delete imgs[id];phOpened(card,"Photo viewed • Expired");bub.onclick=null;bub.style.cursor="";clearTimeout(t);
  if(mode=="random"&&ws&&ws.readyState==1)ws.send(JSON.stringify({t:"opened",id}))};
 const t=setTimeout(done,1e4);v.onclick=done}
function send(){const i=$("#msg"),t=i.value.trim();if(!t||!live)return;
 if(BAN.test(t))return toast("Links, social handles and platform names aren't allowed");
 seq++;const id=(me.gid||"000000").slice(0,6)+"."+seq,re=F1.rep;ws.send(JSON.stringify({t:"msg",text:t,id,n:seq,re}));
 add(t,"me",{a:me.avatar,p:selfP(),id,seq,re,who:me.name,tick:mode=="random",time:mode=="global"});F1.rep=null;drawReply(F1);
 $(".open").style.display="none";tr.push({w:"me",t,ts:Date.now()});i.value="";grow(i);stopTyping()}
/* textarea (not <input>): Android shows its key/card/location Autofill bar above the keyboard for inputs, which left a big gap. Enter sends, Shift+Enter = new line. */
const grow=el=>{el.style.height="auto";el.style.height=Math.min(el.scrollHeight,96)+"px"};
const enterSends=(el,fn)=>{el.addEventListener("keydown",e=>{if(e.key=="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();fn()}});el.addEventListener("input",()=>grow(el))};
$("#send").onclick=send;enterSends($("#msg"),send);$("#msg").oninput=typingOut;   /* never return false from a key handler: it blocks typing */
$$(".op").forEach(b=>b.onclick=()=>{$("#msg").value=b.textContent;send()});
$("#pic").onchange=e=>{const f=e.target.files[0];if(!f||!live)return;const im=new Image();im.onload=()=>{
 const s=Math.min(1,800/im.width),c=document.createElement("canvas");c.width=im.width*s;c.height=im.height*s;
 c.getContext("2d").drawImage(im,0,0,c.width,c.height);const data=c.toDataURL("image/webp",.7);pendingImgs.push(data);ws.send(JSON.stringify({t:"img",data}))};im.src=URL.createObjectURL(f);e.target.value=""};
$("#rep").onclick=()=>ws&&ws.send('{"t":"report"}');
$("#fr").onclick=()=>api("/api/friend/",{username:$("#fr").dataset.u}).then(r=>r.error?toast(r.error):toast("Friend request sent to "+$("#fr").dataset.u,"ok"));
$("#sv").onclick=()=>{const m=tr.filter(x=>x.ts>Date.now()-KEEP);if(!m.length)return toast("Nothing to save yet");const s=JSON.parse(LS.fc_saved||"[]");
 s.unshift({n:peer,t:Date.now(),p:curP,m:m.slice(-50).map(x=>[x.w,x.t])});LS.fc_saved=JSON.stringify(s.slice(0,10));toast("Chat saved on this device")};
const skipReset=()=>{const b=$("#skip");b.classList.remove("warn");b.innerHTML=ic("refresh")+"New Stranger"};
$("#skip").onclick=()=>{const b=$("#skip");if(b.classList.contains("warn")){clearTimeout(skipT);skipReset();ws.send('{"t":"find"}');return}   /* 2 clicks to skip */
 b.classList.add("warn");b.textContent="Tap again to skip";skipT=setTimeout(skipReset,2500)};
$("#leave").onclick=()=>{ws.send('{"t":"leave"}');ws.close();location.reload()};
$("#tk").onclick=()=>{const p=$("#pop");p.classList.toggle("on");p.innerHTML="";
 ["All","Female","Male","Gay","Lesbian","Trans"].forEach(v=>{const b=document.createElement("button");b.className="btn ghost";b.innerHTML=(v=="All"?"":ic("crown"))+(v=="All"?"Anyone":v);
  b.onclick=()=>{p.classList.remove("on");if(v!="All"&&!acct.vip)return toast("VIP feature: open the VIP panel to get a plan");
   api("/api/filter/",{v}).then(a=>{if(a.error)return toast(a.error);refresh(a);ws.send(JSON.stringify({t:"want",v}));toast("Talking to: "+(v=="All"?"Anyone":v))})};p.append(b)})};

/* ---------- account state, red counts, notification cards ---------- */
const badges=()=>{const f=cnt.fr+cnt.acc,t=f+cnt.msg,m=$("#mbadge");m.hidden=!t;m.textContent=t>99?"99+":t;
 [["fr",f],["msg",cnt.msg]].forEach(([k,v])=>{const b=$("#n-"+k);b.hidden=!v;b.textContent=v>99?"99+":v});document.title=(t?`(${t}) `:"")+baseTitle};
const recount=()=>api("/api/me/").then(a=>{if(a.auth){cnt.fr=a.fr||0;cnt.msg=a.msg||0;badges()}});
function refresh(a){acct=a;if(a.auth){listen();cnt.fr=a.fr||0;cnt.msg=a.msg||0}else{cnt.fr=cnt.msg=cnt.acc=0}badges();
 $$("[data-w]").forEach(x=>{x.classList.toggle("lock",!a.vip&&x.dataset.w!="All");x.classList.toggle("sel",x.dataset.w==(a.interested_in||"All"))});
 $("#dnm").textContent=a.auth?a.name:"Guest";$("#dav").textContent=(a.auth?a.name:"G")[0].toUpperCase();
 const b=$("#dbadge");b.textContent=a.auth?(a.vip?"VIP":a.guest?"Guest":"Member"):"Guest Account";b.className="badge"+(a.vip?" vip":"");
 $("#flush").hidden=!a.guest;if(a.guest)$("#flushtxt").textContent=`Your friends, messages and profile are deleted in ${a.guest_days} day${a.guest_days>1?"s":""}. Sign up now to keep them.`}
const meP=api("/api/me/").then(a=>{refresh(a);return a});
$("#flushbtn").onclick=()=>openDrawer("acct");
function notify(d){const box=$("#notifs"),c=document.createElement("div");c.className="ncard";c.innerHTML=`${ava({name:d.from,avatar:d.avatar})}<div><b></b><span class="t"></span></div>`;
 c.querySelector("b").textContent=d.from;c.querySelector(".t").textContent=d.preview||"New message";c.onclick=()=>{c.remove();openThread(d.from,true)};box.append(c);beep();setTimeout(()=>c.remove(),7000)}
function listen(){if(ns)return;ns=new WebSocket((location.protocol=="https:"?"wss://":"ws://")+location.host+"/ws/chat/");
 ns.onopen=()=>ns.send('{"t":"listen"}');ns.onclose=()=>{ns=null};
 ns.onmessage=e=>{const d=JSON.parse(e.data);
  if(d.t=="dm"){if(dmOpen==d.from)dmLoad();else{cnt.msg++;badges();notify(d)}}
  else if(d.t=="dmseen"||d.t=="dmreact"){if(dmOpen==d.from)dmLoad()}
  else if(d.t=="dmtyping"){if(dmOpen==d.from){const x=$("#dmt");if(x){x.hidden=!d.on;x.textContent=d.on?d.from+" is typing…":"";clearTimeout(dmTT);if(d.on)dmTT=setTimeout(()=>{x.hidden=true},4000)}}}
  else if(d.t=="freq"){cnt.fr++;badges();toast("Friend request received from "+d.from,"ok")}
  else if(d.t=="facc"){cnt.acc++;badges();toast(d.from+" accepted your friend request","ok")}}}

/* ---------- personal chat: inbox thread in the drawer, or full screen (same design as random chat) ---------- */
const threadHTML=()=>`<div class="thread"><div class="peer"><button class="ib flat" id="dmb" aria-label="Back">${ic("arrow-left")}</button><img id="dpav" class="av2" alt="" width="40" height="40"><div class="pinfo"><div class="pn" id="dmp"><span id="dpn"></span></div><div class="badges" id="dpb"></div></div><div class="pact"><button class="ib" id="dmfull" aria-label="Full screen" title="Full screen">${ic("expand")}</button></div></div>
 <div class="logwrap"><div id="dml" class="log"></div><button class="jump" id="dmj" hidden></button></div><div id="dmt" class="typing" hidden></div><div id="dmr" class="replybar" hidden></div>
 <div class="composer"><div class="pill2"><textarea id="dmi" rows="1" maxlength="500" placeholder="Message" aria-label="Message" name="chat-message" autocomplete="off" autocorrect="on" autocapitalize="sentences" spellcheck="true" enterkeyhint="send" data-lpignore="true" data-form-type="other"></textarea></div><button class="ib blue" id="dms" aria-label="Send">${ic("send")}</button></div></div>`;
let dmLoad=()=>{};
function closeFull(){const h=$("#dmfs");h.classList.remove("on");h.innerHTML="";FD=null;dmOpen="";dmWith="";clearInterval(dmT)}
function openThread(u,full){clearInterval(dmT);dmWith=u;dmOpen=u;const host=full?$("#dmfs"):$("#panel");
 if(full){$("#panel").innerHTML="";closeDrawer();host.classList.add("on")}else{$("#dmfs").classList.remove("on");$("#dmfs").innerHTML=""}   /* only ONE thread DOM may exist: duplicate ids would send updates to the hidden copy */
 host.innerHTML=threadHTML();FD=mkFeed($("#dml"),$("#dmj"));FD.replyEl=$("#dmr");bindMsgMenu(FD);
 FD.log.onscroll=()=>{if(atBottom(FD)){FD.unseen=0;FD.jump.hidden=true}};FD.jump.onclick=()=>toBottom(FD);
 if(full)$("#dmfull").style.display="none";else $("#dmfull").onclick=()=>openThread(u,true);
 $("#dmb").onclick=()=>full?closeFull():panel("msg");$("#dpn").textContent=u;$("#dmp").onclick=$("#dpav").onclick=()=>openByUser(u);
 let count=0;
 const load=()=>api("/api/dm/?u="+encodeURIComponent(u)).then(r=>{if(!FD||!$("#dml")||!r.m)return;const F=FD,was=atBottom(F),top=F.log.scrollTop,pe=r.peer;
  $("#dpav").src=avUrl(pe.avatar);$("#dpav").style.visibility=pe.avatar?"visible":"hidden";
  $("#dpb").innerHTML=(pe.gender?`<span class="bdg${pe.gender=="Female"?" f":""}">${ic(pe.gender=="Female"?"female":"male")}${esc(pe.gender)}</span>`:"")+`<span class="bdg on">${ic("check")}Friends</span>`+(pe.guest?'<span class="bdg">Guest</span>':"");
  F.log.innerHTML="";F.msgs={};const pp={name:u,avatar:pe.avatar,gender:pe.gender,identity:pe.identity,country:pe.country,user:u,vip:pe.vip,guest:pe.guest};
  r.m.forEach(m=>{add(m.text,m.mine?"me":"",{a:m.mine?me&&me.avatar||"":pe.avatar,p:m.mine?undefined:pp,ts:m.ts*1000,time:true,tick:m.mine,seen:m.seen,id:m.id,re:m.re,who:m.mine?acct.name:u,nogroup:false},F);
   const rx={};Object.entries(m.rx||{}).forEach(([w,k])=>rx[w==acct.name?"me":w]=k);F.msgs[m.id].rx=rx;renderRx(F,m.id)});
  const fresh=r.m.filter(m=>!m.mine).length;if(!was&&fresh>count&&count){F.log.scrollTop=top;F.unseen=fresh-count;showJump(F)}else if(was)toBottom(F);else F.log.scrollTop=top;count=fresh;recount()});
 dmLoad=load;load();dmT=setInterval(load,15000);
 const sendDm=()=>{const i=$("#dmi"),t=i.value.trim();if(!t)return;const rep=FD.rep;api("/api/dm/",{username:u,text:t,reply:rep&&rep.id}).then(r=>{if(r.error)return toast(r.error);i.value="";grow(i);FD.rep=null;drawReply(FD);dmStopTyping();load().then(()=>{if(FD)toBottom(FD)})})};
 $("#dms").onclick=sendDm;enterSends($("#dmi"),sendDm);
 $("#dmi").oninput=()=>{if(!ns||ns.readyState!=1)return;const n=Date.now();if(n-dmSent>2500){ns.send(JSON.stringify({t:"dmtyping",to:u,on:true}));dmSent=n}clearTimeout(dmStop);dmStop=setTimeout(dmStopTyping,3000)};
 const dmStopTyping=()=>{clearTimeout(dmStop);if(dmSent&&ns&&ns.readyState==1)ns.send(JSON.stringify({t:"dmtyping",to:u,on:false}));dmSent=0}}

/* ---------- drawer ---------- */
const openDrawer=p=>{drawer.classList.add("on");panel(p||"hist")},closeDrawer=()=>drawer.classList.remove("on");
$("#menu").onclick=()=>openDrawer();$("#vipb").onclick=()=>openDrawer("vip");$("#dclose").onclick=closeDrawer;
$("#dnew").onclick=()=>{closeDrawer();ws&&ws.readyState==1&&mode=="random"?ws.send('{"t":"find"}'):location.reload()};
$$("[data-p]").forEach(b=>b.onclick=()=>panel(b.dataset.p));
document.addEventListener("keydown",e=>{if(e.key=="Escape"){closeCtx();if($("#dmfs").classList.contains("on"))closeFull();else{closeDrawer();closeOnb();closeP()}}});
function panel(p){clearInterval(dmT);dmOpen="";$$("[data-p]").forEach(b=>b.classList.toggle("sel",b.dataset.p==p));
 if(p=="fr"&&acct.auth){cnt.fr=0;cnt.acc=0;badges();api("/api/friends/seen/",{})}   /* seen -> red count disappears */
 (PANELS[p]||PANELS.acct)($("#panel"))}
const plans=()=>(acct.plans||[]).map(([d,p])=>`<button class="btn plan" data-buy="${d}"><b>${d} days</b><span>₹${p}</span></button>`).join("");
const PANELS={
 hist(el){let h=JSON.parse(LS.fc_history||"[]").map(x=>typeof x=="string"?{name:x}:x).reverse();
  el.innerHTML="<h3>Last 4 chats</h3>"+(h.length?'<div class="list">'+h.map((p,i)=>`<button class="item" data-h="${i}">${ava(p)}<span>${esc(p.name)}</span></button>`).join("")+"</div>":'<p class="note">No chats yet.</p>')+
   `<p class="note blur">See more</p><p class="note">${ic("lock")} Older chats are locked for guests.</p>`;
  el.querySelectorAll("[data-h]").forEach(b=>b.onclick=()=>openProfile(h[b.dataset.h]))},
 vip(el){el.innerHTML=`<h3>VIP perks</h3><ul class="perks"><li>${ic("check")}Choose who you talk to: Female, Male, Gay, Lesbian or Trans</li><li>${ic("check")}Unlimited photo sharing (free accounts get 2 per day)</li><li>${ic("check")}VIP badge on your profile</li></ul>`+
   (acct.vip?`<div><label class="lbl" for="fl">Match with</label><select id="fl"><option>All</option><option>Female</option><option>Male</option><option>Gay</option><option>Lesbian</option><option>Trans</option></select></div><p class="note">VIP until ${esc(acct.vip_until)}. Applies to your next match.</p>`:"")+
   (acct.auth?`<span class="lbl">${acct.vip?"Extend your VIP":"Pick a plan"}</span><div class="stack">${plans()}</div>`:'<p class="note">Start a chat first, then pick a plan.</p>');
  el.querySelectorAll("[data-buy]").forEach(b=>b.onclick=()=>buy(+b.dataset.buy));const f=$("#fl");
  if(f){f.value=acct.interested_in;f.onchange=()=>api("/api/filter/",{v:f.value}).then(a=>a.error?toast(a.error):(refresh(a),toast("Saved. Applies from your next chat.")))}},
 set(el){const m=me||{};el.innerHTML=`<h3>Settings</h3><div class="stack"><div><label class="lbl" for="sN">Display name</label><input id="sN" maxlength="24" value="${esc(m.name||"")}"></div>
  <div class="cols"><div><label class="lbl" for="sG">Gender</label><select id="sG"><option>Male</option><option>Female</option></select></div><div><label class="lbl" for="sC">Country</label><select id="sC"><option>IN</option><option>US</option><option>UK</option><option>CA</option><option>AU</option><option>Other</option></select></div></div>
  <div><label class="lbl" for="sI">Identity (optional)</label><select id="sI"><option value="">Prefer not to say</option><option>Gay</option><option>Lesbian</option><option>Trans</option></select></div><button class="btn" id="sS">Save</button></div><div id="blk"></div>`;
  $("#sG").value=m.gender||"Male";$("#sI").value=m.identity||"";$("#sC").value=m.country||"IN";
  $("#sS").onclick=()=>{if(!me)return toast("Start a chat first to create your profile");me.name=$("#sN").value.trim()||me.name;
   if(me.gender!=$("#sG").value)delete me.avatar;me.gender=$("#sG").value;me.identity=$("#sI").value;me.country=$("#sC").value;LS.fc_guest_session=JSON.stringify(me);toast("Saved. Applies from your next chat.")};
  if(acct.auth)api("/api/blocks/").then(r=>{if(!r.blocks.length)return;$("#blk").innerHTML='<h3>Blocked users</h3><div class="list">'+r.blocks.map(b=>`<div class="item"><span style="flex:1">${esc(b.name||"User")}</span><button class="btn ghost" data-ub="${b.pid}">Unblock</button></div>`).join("")+"</div>";
   $$("[data-ub]").forEach(x=>x.onclick=()=>api("/api/unblock/",{pid:x.dataset.ub}).then(()=>{toast("Unblocked");panel("set")}))})},
 fr(el){if(!acct.auth){el.innerHTML='<p class="note">Start a chat to add friends.</p>';return}
  api("/api/friends/").then(f=>{const P=n=>ava({name:n,avatar:f.avatars[n]});
   el.innerHTML=`<h3>Requests (${f.requests.length})</h3><div class="list">`+f.requests.map(n=>`<div class="item"><button class="item" style="border:0;padding:0;background:none;flex:1" data-pf="${esc(n)}">${P(n)}<span>${esc(n)}</span></button><button class="btn" data-add="${esc(n)}">Accept</button></div>`).join("")+
    `</div><h3>Friends</h3>`+(f.friends.length?'<div class="list">'+f.friends.map(n=>`<button class="item" data-pf="${esc(n)}">${P(n)}<span>${esc(n)}</span></button>`).join("")+"</div>":'<p class="note">None yet. Tap the add-friend button during a chat.</p>');
   el.querySelectorAll("[data-pf]").forEach(b=>b.onclick=()=>openByUser(b.dataset.pf));
   el.querySelectorAll("[data-add]").forEach(b=>b.onclick=()=>api("/api/friend/",{username:b.dataset.add}).then(()=>{toast("You and "+b.dataset.add+" are now friends","ok");panel("fr")}))})},
 msg(el){if(!acct.auth){el.innerHTML='<p class="note">Start a chat to message friends.</p>';return}
  api("/api/friends/").then(f=>{el.innerHTML="<h3>Messages</h3>"+(f.friends.length?'<div class="list">'+f.friends.map(n=>`<button class="item" data-dm="${esc(n)}">${ava({name:n,avatar:f.avatars[n]})}<span>${esc(n)}</span>${f.unread[n]?`<span class="n">${f.unread[n]}</span>`:""}</button>`).join("")+"</div>":'<p class="note">Add friends to message them.</p>');
   el.querySelectorAll("[data-dm]").forEach(b=>b.onclick=()=>openThread(b.dataset.dm,false))})},
 sv(el){const s=JSON.parse(LS.fc_saved||"[]");
  el.innerHTML="<h3>Saved chats</h3>"+(s.length?'<div class="list">'+s.map((c,i)=>`<button class="item" data-i="${i}">${ava(c.p||{name:c.n})}<span>${esc(c.n)} · ${new Date(c.t).toLocaleDateString()}</span></button>`).join("")+"</div>":`<p class="note">Tap the bookmark button during a chat to save it on this device.</p>`);
  el.querySelectorAll("[data-i]").forEach(b=>b.onclick=()=>{const c=s[b.dataset.i];
   el.innerHTML=`<div class="dmh"><button class="ib flat" id="sb" aria-label="Back">${ic("arrow-left")}</button><button class="item" id="sp" style="flex:1">${ava(c.p||{name:c.n})}<b>${esc(c.n)}</b></button></div><div class="dml">`+c.m.map(x=>`<div class="dm${x[0]=="me"?" me":""}">${esc(x[1])}</div>`).join("")+"</div>";
   $("#sb").onclick=()=>panel("sv");$("#sp").onclick=()=>openProfile(c.p||{name:c.n})})},
 acct(el){if(acct.auth&&!acct.guest){el.innerHTML=`<h3>${esc(acct.name)}</h3><button class="btn ghost" id="lo">Log out</button>`;$("#lo").onclick=()=>api("/api/logout/",{}).then(()=>{refresh({auth:false});panel("acct")});return}
  const g=acct.guest;el.innerHTML=(g?`<h3>Guest account</h3><p class="note">Your friends, messages and profile are deleted in ${acct.guest_days} day${acct.guest_days>1?"s":""}. Sign up now to keep everything.</p>`:`<h3>Save your profile</h3><p class="note">Optional. Sign up to keep friends and messages.</p>`)+
   `<div class="stack"><input id="acU" placeholder="Username" autocomplete="username"><input id="acP" type="password" placeholder="Password (6+ chars)" autocomplete="current-password"><div class="row"><button class="btn" id="su" style="flex:1">Sign up</button><button class="btn ghost" id="li" style="flex:1">Log in</button></div></div>`;
  const go=path=>api(path,{username:$("#acU").value,password:$("#acP").value}).then(a=>{if(a.error)return toast(a.error);refresh(a);if(path.includes("signup"))toast("You're all set. Your data is kept.","ok");panel("acct")});$("#li").onclick=()=>go("/api/login/");$("#su").onclick=()=>go("/api/signup/")}};
function buy(d){api("/api/pay/order/",{days:d}).then(o=>{if(o.error)return toast(o.error);
 const go=()=>new Razorpay({key:o.key,order_id:o.order_id,name:"FlickChat VIP",description:d+" days",handler:r=>api("/api/pay/verify/",{order_id:r.razorpay_order_id,payment_id:r.razorpay_payment_id,signature:r.razorpay_signature}).then(a=>a.error?toast(a.error):(refresh(a),panel("vip"),toast("VIP activated!","ok")))}).open();
 if(window.Razorpay)go();else{const s=document.createElement("script");s.src="https://checkout.razorpay.com/v1/checkout.js";s.onload=go;document.head.append(s)}})}
/* if the stylesheet is missing/stale the sticky header rule is absent: tell the user how to fix it */
if(getComputedStyle($(".app")).position!=="sticky")$("#stale").style.display="block";

/* Keep the chat exactly the size of the VISIBLE area. When the phone keyboard opens the composer stays glued to it, the header stays on top and the messages stay in between. */
function fit(){const v=window.visualViewport,r=document.documentElement.style;r.setProperty("--vh",(v?v.height:innerHeight)+"px");r.setProperty("--vt",((v&&v.offsetTop)||0)+"px")}
function refit(){const keep=[F1,FD].map(F=>F&&atBottom(F));fit();requestAnimationFrame(()=>[F1,FD].forEach((F,i)=>{if(F&&keep[i])F.log.scrollTop=F.log.scrollHeight}))}
fit();if(window.visualViewport){visualViewport.addEventListener("resize",refit);visualViewport.addEventListener("scroll",fit)}addEventListener("resize",refit);
