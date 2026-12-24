async function send(url, blob){
  const d=new FormData();d.append('img',blob,'qr.png');d.append('csrf',document.querySelector('meta[name=csrf]').content);
  const r=await fetch(url,{method:'POST',body:d}), j=await r.json().catch(()=>({error:'Upload failed'}));
  if(!r.ok) throw Error(j.error||'Upload failed'); return j;
}
function shrink(src,w,h){
  const k=Math.min(1,1200/Math.max(w,h)), c=document.createElement('canvas');
  c.width=w*k;c.height=h*k;const x=c.getContext('2d');x.fillStyle='#fff';x.fillRect(0,0,c.width,c.height);
  x.drawImage(src,0,0,c.width,c.height);return new Promise(r=>c.toBlob(r,'image/png'));
}
function scanner(root,url,done){
  const [file,cam,video,out]=['input','button','video','p'].map(s=>root.querySelector(s));
  let stream, timer;
  const stop=()=>{clearTimeout(timer);stream?.getTracks().forEach(t=>t.stop());stream=null;video.hidden=true};
  file.onchange=async()=>{const f=file.files[0];if(!f)return;out.textContent='Reading…';
    try{const i=await createImageBitmap(f);done(await send(url,await shrink(i,i.width,i.height)))}
    catch(e){out.textContent=e.message}file.value=''};
  cam.onclick=async()=>{if(stream)return stop();
    try{stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:'environment'}})}
    catch{out.textContent='Camera unavailable. Upload a photo instead.';return}
    video.srcObject=stream;video.hidden=false;await video.play();
    const tick=async()=>{if(!stream)return;
      try{const j=await send(url,await shrink(video,video.videoWidth,video.videoHeight));stop();done(j)}
      catch(e){out.textContent=e.message;if(stream)timer=setTimeout(tick,700)}};tick()};
  return stop;
}
