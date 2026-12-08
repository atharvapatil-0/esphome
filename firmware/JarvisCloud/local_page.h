#pragma once
static const char LOCAL_PAGE[] PROGMEM = R"PAGE(<!doctype html><html lang="en">
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Jarvis Offline</title><style>
*{box-sizing:border-box}body{background:#0b1220;color:#eef5ff;font:16px system-ui,sans-serif;margin:0} main{max-width:620px;margin:auto;padding:20px}
section{border:1px solid #33435c;border-radius:18px;padding:18px;background:#151f30;margin:14px 0}h1{margin:0}.muted{color:#b1c1db;font-size:14px}input,button,select{font:inherit;padding:12px;border-radius:10px;border:1px solid #486081;background:#20314a;color:inherit}input{width:100%;margin:8px 0}button{margin:3px;cursor:pointer}a{color:#9dcdff}#reply{white-space:pre-wrap;overflow-wrap:anywhere} .eyes{display:flex;justify-content:center;gap:30px;margin:20px}.eyes i{background:#91dcff;width:50px;height:40px;border-radius:12px;animation:blink 4s infinite}.eyes[data-face=Sleep] i,.eyes[data-face=Sad] i{height:9px}.eyes[data-face=Happy] i{border-radius:50% 50% 10px 10px;height:25px}.eyes[data-face=Surprised] i{height:55px}@keyframes blink{0%,95%,100%{transform:scaleY(1)}97%{transform:scaleY(.1)}}
</style><main><h1>Jarvis Offline</h1><p class="muted">Commands are classified by a trained intent model on your ESP32. No internet needed for basic commands.</p>
<section><div class="eyes" id="eyes"><i></i><i></i></div><p id="status" role="status">Ready</p>
<form id="form"><label for="lang">Reply language</label><select id="lang"><option value="en-IN">English</option><option value="hi-IN">हिन्दी</option><option value="mr-IN">मराठी</option></select>
<input id="text" maxlength="300" placeholder="Hello, tell me a joke, happy..." required><button type="submit">Ask Jarvis</button></form>
<div><button data-q="hello">Hello</button><button data-q="tell me a joke">Joke</button><button data-q="what time is it">Time</button><button data-q="happy">Happy</button><button data-q="sad">Sad</button><button data-q="sleep">Sleep</button><button data-q="wake up">Wake</button></div>
<p id="reply" aria-live="polite"></p><p id="model" class="muted"></p><a hidden id="cloud">Open online Jarvis</a>
<p class="muted">Type or use your phone keyboard's installed offline dictation, if available. This HTTP page does not request microphone access. Speech output depends on installed phone voices.</p></section>
</main><script>
const $=id=>document.getElementById(id);
let busy=false;
function speak(text){if(!window.speechSynthesis)return;const u=new SpeechSynthesisUtterance(text);u.lang=$('lang').value;const v=speechSynthesis.getVoices().find(v=>v.localService&&v.lang.startsWith(u.lang.slice(0,2)));if(!v)return;u.voice=v;speechSynthesis.cancel();speechSynthesis.speak(u);}
async function ask(q){if(busy||!q.trim())return;busy=true;$('status').textContent='Thinking...';$('cloud').hidden=true;const lang=$('lang').value, now=new Date();
try{const r=await fetch('/ask',{method:'POST',body:new URLSearchParams({text:q,lang,time:now.toLocaleTimeString(lang,{hour:'numeric',minute:'2-digit'}),date:now.toLocaleDateString(lang,{weekday:'long',day:'numeric',month:'long',year:'numeric'})})});
const v=await r.json();if(!r.ok)throw Error(v.reply||'Request failed');$('reply').textContent=v.reply;$('model').textContent=v.intent+' · similarity '+Math.round(v.score*100)+'%';$('eyes').dataset.face=v.face;$('status').textContent=v.face;
if(v.handoff){$('cloud').href=v.cloud+'/#command='+encodeURIComponent(q);$('cloud').hidden=false;}speak(v.reply);}
catch(e){$('status').textContent=e.message;}finally{busy=false;}}
$('form').onsubmit=e=>{e.preventDefault();ask($('text').value);$('text').value='';};
document.querySelectorAll('[data-q]').forEach(b=>b.onclick=()=>ask(b.dataset.q));
</script></html>)PAGE";
