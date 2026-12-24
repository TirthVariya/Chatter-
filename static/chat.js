const $=id=>document.getElementById(id), token=document.querySelector('meta[name=csrf]').content;
let peer=null, last=0, busy=false, people=[];
const el=(tag,text,cls='')=>Object.assign(document.createElement(tag),{textContent:text,className:cls});
const get=async url=>{const r=await fetch(url);if(r.redirected)location='/login';return r.json()};
function draw(){
  const q=$('find').value.toLowerCase();
  $('users').replaceChildren(...people.filter(u=>u.name.toLowerCase().includes(q)).map(u=>{
    const b=el('button',''),i=el('img','');i.src=`/avatar/${u.id}`;i.alt='';b.append(i,el('span',u.name));b.title=`ID ${u.code.slice(0,4)}`;b.ariaCurrent=u.id===peer;b.onclick=()=>open_(u);return b}));
  if(!people.length)$('users').append(el('p','It’s quiet here. Tap “Add friend” and scan someone’s QR to start chatting.','hint'));
}
function open_(u){peer=u.id;last=0;$('peer').textContent=u.name;$('peerBio').textContent=u.bio||'';$('log').replaceChildren();
  $('send').hidden=false;$('app').classList.add('open');draw();poll();$('text').focus()}
async function poll(){
  if(!peer||busy)return;busy=true;const id=peer;
  try{
    const rows=await get(`/api/messages/${id}?after=${last}`);
    if(id===peer)for(const m of rows){
      const d=el('div',m.body,m.mine?'msg me':'msg');
      d.append(el('small',new Date(m.ts.replace(' ','T')+'Z').toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'})));
      $('log').append(d);last=m.id;$('log').scrollTop=$('log').scrollHeight}
  }finally{busy=false}
}
$('send').onsubmit=async e=>{e.preventDefault();const body=$('text').value.trim();if(!body)return;
  const r=await fetch(`/api/messages/${peer}`,{method:'POST',headers:{'Content-Type':'application/json','X-CSRF':token},body:JSON.stringify({body})});
  if(r.ok){$('text').value='';poll()}};
$('find').oninput=draw;
const stop=scanner($('addBox'),'/api/contacts',async u=>{$('addBox').close();await load();open_(people.find(p=>p.id===u.id))});
const openAdd=()=>{$('addBox').querySelector('p').textContent='';$('addBox').showModal()};
$('add').onclick=e=>{e.preventDefault();openAdd()};
if(new URLSearchParams(location.search).has('add')){history.replaceState(null,'','/');openAdd()}
$('addBox').onclose=stop;
$('back').onclick=()=>$('app').classList.remove('open');
const load=async()=>{people=await get('/api/users');draw()};
load();setInterval(poll,2000);setInterval(load,5000);
