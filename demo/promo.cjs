#!/usr/bin/env node
// promo.cjs: render a storyboard (JSON) into a promotional demo video.
//
//   node promo.cjs demo/storyboard.json [--out demo/demo] [--gif-width 960] [--gif-fps 12] [--fps 15] [--var name=value]...
//
// Writes <out>.mp4 and <out>.gif. Every frame is a pure function of time: the page
// exposes seek(t), Playwright steps the clock and takes a JPEG per frame, and
// ffmpeg encodes. Paths in the storyboard are relative to the storyboard file.
//
// Scene types (each takes "dur" in seconds):
//   title    { text, sub }
//   chat     { user, agent, result?, caption? }      ask an assistant, get the result
//   split    { title?, file?, code, cmd?, result, caption? }   source left, result right
//   terminal { title?, lines: [{cmd} | {out}] }      a short, large-type shell session
//   stack    { title?, items: [{code} | {result}] }  cards piling up, tilted
//   gallery  { title?, items: [result...] }          a grid of results popping in
//   outro    { text, sub?, cmd?, url? }
// A "result" is a path to an .svg/.png/.jpg/.html file, or {"html": "..."}.
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFileSync } = require('child_process');
const { chromium } = require('playwright');

const args = process.argv.slice(2);
const opt = (name, dflt) => {
  const i = args.indexOf(name);
  return i >= 0 ? args[i + 1] : dflt;
};
const boardPath = args[0];
if (!boardPath) {
  console.error('usage: node promo.cjs <storyboard.json> [--out demo/demo]');
  process.exit(2);
}
// --var name=value replaces {{name}} anywhere in the storyboard (counts, versions...).
const vars = {};
args.forEach((a, i) => {
  if (a === '--var') {
    const [k, ...v] = args[i + 1].split('=');
    vars[k] = v.join('=');
  }
});
const board = JSON.parse(fs.readFileSync(boardPath, 'utf8').replace(/\{\{(\w+)\}\}/g, (m, k) => (k in vars ? vars[k] : m)));
const base = path.dirname(path.resolve(boardPath));
const out = opt('--out', path.join(path.dirname(boardPath), 'demo'));
const fps = Number(opt('--fps', board.fps || 15));
const gifWidth = Number(opt('--gif-width', board.gifWidth || 960));
const [W, H] = board.size || [1280, 720];

const MIME = { '.svg': 'image/svg+xml', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.gif': 'image/gif', '.webp': 'image/webp' };
function asset(ref) {
  if (ref == null) return null;
  if (typeof ref === 'object') return { html: ref.html };
  const p = path.resolve(base, ref);
  const ext = path.extname(p).toLowerCase();
  if (ext === '.html') return { html: fs.readFileSync(p, 'utf8') };
  if (ext === '.svg') return { svg: fs.readFileSync(p, 'utf8') };
  if (ext === '.txt') return { text: fs.readFileSync(p, 'utf8') };
  const data = fs.readFileSync(p).toString('base64');
  return { src: `data:${MIME[ext] || 'application/octet-stream'};base64,${data}` };
}
function code(ref) {
  if (typeof ref !== 'string') return '';
  const p = path.resolve(base, ref);
  if (!(fs.existsSync(p) && fs.statSync(p).isFile())) return ref;
  // A JSON Schema pointer is noise on screen.
  return fs.readFileSync(p, 'utf8').split('\n').filter((l) => !/"\$schema"\s*:/.test(l)).join('\n');
}

// Resolve every file reference before the page sees the storyboard.
const scenes = board.scenes.map((s) => {
  const r = { ...s };
  if (s.result !== undefined) r.result = asset(s.result);
  if (s.code !== undefined) r.code = code(s.code);
  if (s.items) r.items = s.items.map((it) => (typeof it === 'string' || it.html ? { result: asset(it) } : it.code !== undefined ? { code: code(it.code), lang: it.lang, file: it.file } : { result: asset(it.result), label: it.label }));
  return r;
});
const theme = { bg: '#0f1222', panel: '#171b30', ink: '#e8eaf6', dim: '#9aa3c7', accent: '#7c9cff', accent2: '#5ee6c5', userBubble: '#2f47b8', ...(board.theme || {}) };

const page = `<!doctype html><html><head><meta charset="utf-8"><style>
:root{--me:${theme.userBubble};--bg:${theme.bg};--panel:${theme.panel};--ink:${theme.ink};--dim:${theme.dim};--ac:${theme.accent};--ac2:${theme.accent2}}
*{box-sizing:border-box;margin:0}
html,body{width:${W}px;height:${H}px;overflow:hidden;background:var(--bg);color:var(--ink);font-family:Inter,'Segoe UI',Roboto,'DejaVu Sans',sans-serif}
.scene{position:absolute;inset:0;opacity:0;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:48px 56px}
.bgglow{position:absolute;inset:-20%;background:radial-gradient(circle at 30% 20%,color-mix(in srgb,var(--ac) 22%,transparent),transparent 45%),radial-gradient(circle at 80% 90%,color-mix(in srgb,var(--ac2) 16%,transparent),transparent 45%)}
h1{font-size:62px;font-weight:800;letter-spacing:-1.5px;text-align:center;line-height:1.1}
h2{font-size:34px;font-weight:700;letter-spacing:-.5px;text-align:center;margin-bottom:22px}
.sub{font-size:28px;color:var(--dim);margin-top:18px;text-align:center}
.hl{background:linear-gradient(90deg,var(--ac),var(--ac2));-webkit-background-clip:text;background-clip:text;color:transparent}
.mono,pre{font-family:'JetBrains Mono','DejaVu Sans Mono',Menlo,monospace}
.panel{background:var(--panel);border-radius:16px;box-shadow:0 18px 50px rgba(0,0,0,.45);overflow:hidden;border:1px solid rgba(255,255,255,.08)}
.bar{height:34px;display:flex;align-items:center;gap:8px;padding:0 14px;background:rgba(255,255,255,.05);font-size:15px;color:var(--dim)}
.dot{width:12px;height:12px;border-radius:50%;background:#ff5f57}.dot:nth-child(2){background:#febc2e}.dot:nth-child(3){background:#28c840}
pre{font-size:19px;line-height:1.45;padding:16px 20px;white-space:pre;color:var(--ink)}
.k{color:#8fb4ff}.s{color:#a5e8a0}.n{color:#ffb86c}.c{color:var(--dim)}.p{color:var(--ac2)}
.result{background:#fff;border-radius:14px;display:flex;align-items:center;justify-content:center;overflow:hidden;box-shadow:0 18px 50px rgba(0,0,0,.45)}
.result img{width:100%;height:100%;object-fit:contain}
.result .htm{width:100%;height:100%;overflow:hidden;color:#111;background:#fff}
.chat{width:900px;display:flex;flex-direction:column;gap:18px}
.bub{max-width:78%;padding:16px 22px;border-radius:22px;font-size:26px;line-height:1.35}
.me{align-self:flex-end;background:var(--me);color:#fff;border-bottom-right-radius:6px}
.ai{align-self:flex-start;background:var(--panel);border:1px solid rgba(255,255,255,.1);border-bottom-left-radius:6px}
.who{font-size:16px;color:var(--dim);margin-bottom:6px;font-weight:600}
.typing span{display:inline-block;width:10px;height:10px;border-radius:50%;background:var(--dim);margin-right:6px}
.cap{position:absolute;bottom:34px;left:0;right:0;text-align:center;font-size:26px;font-weight:600}
.cap b{color:var(--ac2)}
.pill{display:inline-block;margin-top:28px;padding:14px 26px;border-radius:999px;background:var(--panel);border:1px solid rgba(255,255,255,.12);font-size:26px}
.url{margin-top:18px;font-size:22px;color:var(--dim)}
.card{position:absolute;left:50%;top:54%;transform-origin:center}
</style></head><body><div class="bgglow"></div><div id="root"></div><script>
const SC=${JSON.stringify(scenes)};const W=${W},H=${H};
const FADE=0.35;
const clamp=x=>Math.max(0,Math.min(1,x));
const ease=x=>1-Math.pow(1-clamp(x),3);
const pr=(t,a,b)=>ease((t-a)/(b-a));
const esc=s=>String(s).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
function hi(src,lang){
  let h=esc(src);
  if(lang==='sh'){return h.split('\\n').map(l=>l.startsWith('$ ')?'<span class="p">$</span> '+l.slice(2):'<span class="c">'+l+'</span>').join('\\n');}
  return h.replace(/("(?:[^"\\\\]|\\\\.)*")(\\s*:)?|\\b(-?\\d+(?:\\.\\d+)?|true|false|null)\\b|(#[^\\n]*|\\/\\/[^\\n]*)/g,(m,str,colon,num,com)=>str?(colon?'<span class="k">'+str+'</span>'+colon:'<span class="s">'+str+'</span>'):num?'<span class="n">'+num+'</span>':'<span class="c">'+com+'</span>');
}
function res(r,w,h){
  const d=document.createElement('div');d.className='result';d.style.width=w+'px';d.style.height=h+'px';
  if(!r)return d;
  if(r.svg){d.innerHTML=r.svg;const g=d.querySelector('svg');g.removeAttribute('width');g.removeAttribute('height');g.style.cssText='width:100%;height:100%;padding:16px;color:#111';}
  else if(r.text){const x=document.createElement('pre');x.textContent=r.text.replace(/\s+$/,'');x.style.cssText='color:#111;font-size:'+(r.fs||13)+'px;line-height:1.15;padding:10px';d.appendChild(x);}
  else if(r.src){const i=new Image();i.src=r.src;d.appendChild(i);i.style.padding='14px';}
  else{const x=document.createElement('div');x.className='htm';x.innerHTML=r.html;d.appendChild(x);}
  return d;
}
function codePanel(txt,lang,title,w,h){
  const p=document.createElement('div');p.className='panel';p.style.width=w+'px';if(h)p.style.height=h+'px';
  p.innerHTML='<div class="bar"><i class="dot"></i><i class="dot"></i><i class="dot"></i><span style="margin-left:8px">'+esc(title||'')+'</span></div>';
  const pre=document.createElement('pre');p.appendChild(pre);p._pre=pre;p._lines=hi(txt,lang).split('\\n');return p;
}
function rnd(i){const x=Math.sin(i*9301+49297)*233280;return x-Math.floor(x);}
const B={};
B.title=(s,el)=>{el.innerHTML='<h1>'+s.text+'</h1>'+(s.sub?'<div class="sub">'+s.sub+'</div>':'');const h=el.firstChild,sb=el.children[1];
  return t=>{const a=pr(t,0.1,0.9);h.style.transform='translateY('+(30*(1-a))+'px)';h.style.opacity=a;if(sb){const b=pr(t,0.6,1.3);sb.style.opacity=b;sb.style.transform='translateY('+(20*(1-b))+'px)';}};};
B.outro=(s,el)=>{el.innerHTML='<h1>'+s.text+'</h1>'+(s.sub?'<div class="sub">'+s.sub+'</div>':'')+(s.cmd?'<div class="pill mono">'+esc(s.cmd)+'</div>':'')+(s.url?'<div class="url">'+esc(s.url)+'</div>':'');
  const kids=[...el.children];return t=>kids.forEach((k,i)=>{const a=pr(t,0.1+i*0.35,0.8+i*0.35);k.style.opacity=a;k.style.transform='translateY('+(24*(1-a))+'px) scale('+(0.96+0.04*a)+')';});};
B.chat=(s,el)=>{
  const c=document.createElement('div');c.className='chat';el.appendChild(c);
  const me=document.createElement('div');me.className='bub me';c.appendChild(me);
  const ty=document.createElement('div');ty.className='bub ai typing';ty.innerHTML='<span></span><span></span><span></span>';c.appendChild(ty);
  const ai=document.createElement('div');ai.className='bub ai';ai.innerHTML='<div class="who">'+esc(s.agentName||'Agent')+'</div><div>'+(s.agent||'')+'</div>';c.appendChild(ai);
  let r=null;if(s.result){r=res(s.result,s.resultW||560,s.resultH||300);r.style.marginTop='14px';ai.appendChild(r);}
  const cap=s.caption?Object.assign(document.createElement('div'),{className:'cap',innerHTML:s.caption}):null;if(cap)el.appendChild(cap);
  const cps=s.cps||38,tEnd=0.3+s.user.length/cps;
  return t=>{const n=Math.floor(clamp((t-0.3)/(tEnd-0.3))*s.user.length);me.textContent=s.user.slice(0,n)+(t<tEnd?'▍':'');me.style.opacity=t>0.2?1:0;
    const typing=t>tEnd+0.2&&t<tEnd+1.1;ty.style.display=typing?'block':'none';[...ty.children].forEach((d,i)=>d.style.opacity=0.3+0.7*Math.abs(Math.sin(t*5+i)));
    const a=pr(t,tEnd+1.1,tEnd+1.6);ai.style.display=t>=tEnd+1.1?'block':'none';ai.style.opacity=a;ai.style.transform='translateY('+(16*(1-a))+'px)';
    if(r){const b=pr(t,tEnd+1.5,tEnd+2.2);r.style.opacity=b;r.style.transform='scale('+(0.9+0.1*b)+')';}
    if(cap){const b=pr(t,tEnd+2.2,tEnd+2.8);cap.style.opacity=b;}};};
B.split=(s,el)=>{
  el.style.justifyContent='flex-start';
  const h=s.title?Object.assign(document.createElement('h2'),{innerHTML:s.title}):null;if(h)el.appendChild(h);
  const row=document.createElement('div');row.style.cssText='display:flex;gap:36px;align-items:center;flex:1;width:100%;justify-content:center';el.appendChild(row);
  const avail=H-(s.title?190:110)-(s.caption?60:0);
  const cw=s.codeW||540;const cp=codePanel(s.code,s.lang,s.file,cw,avail);row.appendChild(cp);if(s.fontSize)cp._pre.style.fontSize=s.fontSize+'px';
  if(s.cmd){const cmd=document.createElement('pre');cmd.className='mono';cmd.style.cssText='position:absolute;bottom:0;left:0;right:0;background:rgba(0,0,0,.35);font-size:18px;padding:10px 20px';cp.style.position='relative';cp.appendChild(cmd);cp._cmd=cmd;}
  const rr=res(s.result,s.resultW||(W-112-cw-36),avail);row.appendChild(rr);
  const arrow=null;
  const cap=s.caption?Object.assign(document.createElement('div'),{className:'cap',innerHTML:s.caption}):null;if(cap)el.appendChild(cap);
  const L=cp._lines,tl=s.typeDur||1.6,t0=0.3,t1=t0+tl,tc=t1+0.2,tcEnd=tc+(s.cmd?s.cmd.length/40:0),tr=tcEnd+0.3;
  return t=>{if(h){const a=pr(t,0,0.5);h.style.opacity=a;}
    const n=Math.ceil(clamp((t-t0)/tl)*L.length);cp._pre.innerHTML=L.slice(0,n).join('\\n');
    if(cp._cmd){const m=Math.floor(clamp((t-tc)/(tcEnd-tc||1))*s.cmd.length);cp._cmd.innerHTML=t>=tc?'<span class="p">$</span> '+esc(s.cmd.slice(0,m))+(t<tcEnd+0.3?'▍':''):'';}
    const b=pr(t,tr,tr+0.6);rr.style.opacity=b;rr.style.transform='translateX('+(40*(1-b))+'px) scale('+(0.94+0.06*b)+')';
    if(cap){cap.style.opacity=pr(t,tr+0.5,tr+1.0);}};};
B.terminal=(s,el)=>{
  if(s.title){el.appendChild(Object.assign(document.createElement('h2'),{innerHTML:s.title}));}
  const p=codePanel('', 'sh', s.file||'terminal', s.w||1000, s.h||470);el.appendChild(p);p._pre.style.fontSize=(s.fontSize||24)+'px';
  let t=0.3;const seq=s.lines.map(l=>{const st=t;if(l.cmd!==undefined){t+=l.cmd.length/(s.cps||30)+0.35;}else{t+=l.pause!=null?l.pause:0.45;}return {...l,st,en:t};});
  return tt=>{p._pre.innerHTML=seq.filter(l=>tt>=l.st).map(l=>{if(l.cmd!==undefined){const m=Math.floor(clamp((tt-l.st)/(l.en-l.st-0.3))*l.cmd.length);return '<span class="p">$</span> '+esc(l.cmd.slice(0,m));}return l.html?l.out:'<span class="c">'+esc(l.out)+'</span>';}).join('\\n');};};
B.stack=(s,el)=>{
  const h=s.title?Object.assign(document.createElement('h2'),{innerHTML:s.title}):null;if(h){h.style.cssText='position:absolute;top:40px;left:0;right:0;z-index:999';el.appendChild(h);}
  const per=s.every||0.55,cwid=s.cardW||580,chei=s.cardH||380;
  const cards=s.items.map((it,i)=>{let c;if(it.code!==undefined){c=codePanel(it.code,it.lang,it.file||'',cwid,chei);c._pre.innerHTML=c._lines.slice(0,Math.floor((chei-60)/26)).join('\\n');c._pre.style.fontSize='18px';}else{c=res(it.result,cwid,chei);}
    c.classList.add('card');c.style.zIndex=i+1;el.appendChild(c);const side=i%2?1:-1;
    c._rot=(rnd(i)*14-7);c._x=side*(170+rnd(i+7)*70);c._y=(rnd(i+3)*60-30);return c;});
  return t=>cards.forEach((c,i)=>{const st=0.3+i*per,a=pr(t,st,st+0.4);c.style.opacity=t<st?0:1;
    const sc=1.5-0.5*a;c.style.transform='translate(calc(-50% + '+c._x+'px), calc(-50% + '+(c._y+260*(1-a))+'px)) rotate('+(c._rot*a+(1-a)*c._rot*3)+'deg) scale('+sc+')';});};
B.gallery=(s,el)=>{
  if(s.title)el.appendChild(Object.assign(document.createElement('h2'),{innerHTML:s.title}));
  const cols=s.cols||4,gw=W-112,cw=(gw-(cols-1)*18)/cols,rows=Math.ceil(s.items.length/cols),lab=s.items.some(i=>i.label)?30:0,ch=Math.min(cw*(s.ratio||0.66),(H-(s.title?190:110)-(s.caption?50:0)-(rows-1)*18)/rows-lab);
  const g=document.createElement('div');g.style.cssText='display:grid;gap:18px;grid-template-columns:repeat('+cols+','+cw+'px)';el.appendChild(g);
  const cells=s.items.map(it=>{const w=document.createElement('div');w.style.cssText='display:flex;flex-direction:column;align-items:center;gap:8px;position:relative';w._label=it.label||'';w.appendChild(res(it.result,cw,ch));if(it.label){const l=document.createElement('div');l.className='mono';l.style.cssText='font-size:18px;color:var(--dim)';l.textContent=it.label;w.appendChild(l);}g.appendChild(w);return w;});const per=s.every||0.12;
  const cap=s.caption?Object.assign(document.createElement('div'),{className:'cap',innerHTML:s.caption}):null;if(cap)el.appendChild(cap);
  if(s.zoomIn){
    // Each item opens large in the middle with its name, then flies to its cell.
    const per2=s.every||0.85,big=Object.assign(document.createElement('div'),{className:'mono'});big.style.cssText='position:absolute;left:0;right:0;text-align:center;font-size:34px;font-weight:700;color:var(--ac2);z-index:99';el.appendChild(big);
    let geo=null;const measure=()=>{geo=cells.map(c=>{c.style.transform='none';const r=c.firstChild.getBoundingClientRect(),S=Math.min((s.bigW||720)/r.width,(s.bigH||380)/r.height);return {dx:W/2-(r.left+r.width/2),dy:H/2+15-(r.top+r.height/2),S,h:r.height};});};
    return t=>{if(!geo)measure();let cur=-1;
      cells.forEach((c,i)=>{const g=geo[i],st=0.3+i*per2,a=pr(t,st,st+0.25),f=pr(t,st+0.6,st+0.95);
        if(t<st){c.style.opacity=0;return;}
        const sc=(g.S*(0.85+0.15*a))*(1-f)+f,x=g.dx*(1-f),y=g.dy*(1-f);
        c.style.opacity=a;c.style.zIndex=f<1?10:1;c.style.transform='translate('+x+'px,'+y+'px) scale('+sc+')';
        const l=c.children[1];if(l)l.style.opacity=f;if(t<st+0.95)cur=i;});
      if(cur>=0){const g=geo[cur],st=0.3+cur*per2;big.textContent=cells[cur]._label;big.style.top=(H/2+15+g.h*g.S/2+14)+'px';big.style.opacity=Math.min(pr(t,st+0.05,st+0.3),1-pr(t,st+0.5,st+0.7));}else big.style.opacity=0;
      if(cap)cap.style.opacity=pr(t,0.5+cells.length*per2,1+cells.length*per2);};}
  return t=>{cells.forEach((c,i)=>{const a=pr(t,0.3+i*per,0.7+i*per);c.style.opacity=a;c.style.transform='scale('+(0.8+0.2*a)+')';});if(cap)cap.style.opacity=pr(t,0.5+cells.length*per,1+cells.length*per);};};
let acc=0;const R=SC.map((s,i)=>{const el=document.createElement('div');el.className='scene';document.getElementById('root').appendChild(el);const upd=B[s.type](s,el);const st=acc;acc+=s.dur;return {el,upd,st,dur:s.dur};});
// Trim each drawing's canvas to what is drawn, so a small drawing fills its frame.
document.querySelectorAll('.result > svg').forEach(g=>{try{const b=g.getBBox();if(b.width>0&&b.height>0){const m=Math.max(b.width,b.height)*0.04;g.setAttribute('viewBox',[b.x-m,b.y-m,b.width+2*m,b.height+2*m].join(' '));}}catch(e){}});
// Fit text-mode results to their frame.
document.querySelectorAll('.result > pre').forEach(x=>{const d=x.parentElement,f=parseFloat(x.style.fontSize);const k=Math.min((d.clientWidth-8)/x.scrollWidth,(d.clientHeight-8)/x.scrollHeight);x.style.fontSize=(f*k)+'px';});
window.TOTAL=acc;
window.seek=t=>{R.forEach((r,i)=>{const lt=t-r.st;const first=i===0,last=i===R.length-1;
  const vin=first?1:clamp(lt/FADE),vout=last?1:clamp((r.dur-lt)/FADE);const v=Math.min(vin,vout);
  r.el.style.opacity=(lt>=-0.001&&lt<=r.dur)?v:0;r.el.style.visibility=(lt>=-0.001&&lt<=r.dur)?'visible':'hidden';if(lt>=0&&lt<=r.dur)r.upd(lt);});};
</script></body></html>`;

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'promo-'));
  const browser = await chromium.launch();
  const pg = await browser.newPage({ viewport: { width: W, height: H } });
  const errors = [];
  pg.on('pageerror', (e) => errors.push(String(e)));
  await pg.setContent(page, { waitUntil: 'load' });
  if (errors.length) throw new Error(`storyboard page failed: ${errors.join('; ')}`);
  await pg.evaluate(() => document.fonts.ready);
  const total = await pg.evaluate(() => window.TOTAL);
  const n = Math.round(total * fps);
  for (let f = 0; f < n; f++) {
    await pg.evaluate((t) => window.seek(t), f / fps);
    await pg.screenshot({ path: path.join(tmp, `f${String(f).padStart(5, '0')}.jpg`), type: 'jpeg', quality: 92 });
  }
  if (args.includes('--still')) {
    await pg.evaluate((t) => window.seek(t), Number(opt('--still')));
    await pg.screenshot({ path: `${out}-still.png` });
  }
  await browser.close();
  const inp = ['-y', '-loglevel', 'error', '-framerate', String(fps), '-i', path.join(tmp, 'f%05d.jpg')];
  execFileSync('ffmpeg', [...inp, '-c:v', 'libx264', '-profile:v', 'main', '-level', '4.0', '-pix_fmt', 'yuv420p', '-crf', '20', '-movflags', '+faststart', `${out}.mp4`]);
  const gfps = Number(opt('--gif-fps', Math.min(fps, 12)));
  execFileSync('ffmpeg', [...inp, '-vf', `fps=${gfps},scale=${gifWidth}:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=160:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle`, `${out}.gif`]);
  fs.rmSync(tmp, { recursive: true, force: true });
  console.log(`${out}.mp4 ${out}.gif (${total.toFixed(1)} s, ${n} frames)`);
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
