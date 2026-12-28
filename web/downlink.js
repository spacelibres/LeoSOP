import {tr} from "./i18n.js?v=0.1.105";
import { loadWasm } from "./wasm.js?v=0.1.105";

const $ = id => document.getElementById(id);
const set = (id, value) => { $(id).textContent = value ?? "—"; };
const names = ["video", "all", "qin", "local"];
const regions = new Map();
if (Intl.DisplayNames && document.documentElement.lang !== "en") {
  const regionNames = new Intl.DisplayNames([document.documentElement.lang,"en"],{type:"region"});
  regions.set("United States of America",regionNames.of("US"));
  regions.set("Ukraine",regionNames.of("UA"));
}
const colors = ["#9bf2f1", "#e3dafa", "#9bf2c1", "#ffd276", "#b4d6ff", "#ffbbd1", "#f6ee91", "#b2f8ef"];
const ch = i => "CH " + String(i).padStart(2,"0");
const age = ms => ms == null ? "—" : ms < 1000 ? ms+" ms" : Math.floor(ms/1000)+" s";
const sec = ms => (ms/1000).toFixed(3)+" s";
const pressed = id => $(id).getAttribute("aria-pressed")==="true";
const toggle = id => $(id).setAttribute("aria-pressed",String(!pressed(id)));
const rows = colors.map((color,i) => {
  const row = document.createElement("button");
  row.type="button";
  row.className="row columns";
  row.style.setProperty("--ch",color);
  row.setAttribute("aria-label",ch(i+1)+tr(" 广播详情"));
  row.innerHTML='<span class="label"><span class="channel"></span><span class="if"></span></span>'+
    '<span class="canvas"><canvas class="history"></canvas></span><span class="level"></span>'+
    '<span class="canvas"><canvas class="mini"></canvas></span><span class="last">'+
    '<span class="last-line"><b class="sat"></b><span class="age"></span></span><span class="stamp"></span></span>';
  const parts=Object.fromEntries(["channel","if","history","level","mini","sat","age","stamp"].map(k=>[k,row.querySelector("."+k)]));
  parts.channel.textContent=ch(i+1);
  row.onclick=()=>choose(i+1);
  $("rows").append(row);
  const label=document.createElement("label"), box=document.createElement("input");
  box.type="checkbox";
  box.value=1<<i;
  label.append(box,ch(i+1));
  $("checks").append(label);
  return {row,...parts};
});

let wasm, monitor, view, fixed=0, playing=false, origin=0, tick=0, index=0;
let pairArgs=[3010,0,0], currentMode="video", weak=0, resume=false;
let chart;
const ctx = canvas => {
  const {width:w,height:h}=canvas.getBoundingClientRect();
  const scale=window.devicePixelRatio||1;
  if(canvas.width!==Math.round(w*scale)||canvas.height!==Math.round(h*scale)){
    canvas.width=Math.round(w*scale);
    canvas.height=Math.round(h*scale);
  }
  const c=canvas.getContext("2d");
  c.setTransform(scale,0,0,scale,0,0);
  c.clearRect(0,0,w,h);
  return {w,h,c};
};
function line(c,x,y,u,v,color,size=1){
  c.beginPath(); c.strokeStyle=color; c.lineWidth=size;
  c.moveTo(x,y); c.lineTo(u,v); c.stroke();
}
function curve(c,data,x,y,color,size){
  c.beginPath(); c.strokeStyle=color; c.lineWidth=size;
  data.forEach((v,i)=>c.lineTo(x(v,i),y(v,i)));
  c.stroke();
}
function spectrum(v){
  const {w,h,c}=ctx($("spectrum")), q=v.mode==="qin";
  const font=Math.min(h*.115,Math.max(9,w*.0156));
  c.font="bold "+font+"px Consolas,monospace";
  const x0=font*2.75,x1=w-font*1.7,y0=font*.45,y1=h-font*1.5;
  const low=q? v.fft_start_mhz:228.8, span=q?240:2000, steps=q?4:8;
  const sx=f=>x0+(f-low)/span*(x1-x0);
  const sy=p=>y0+(y1-y0)*Math.min(1,Math.max(0,q?(6-p)/18:-p/120));
  chart={x0,x1,low,span};
  c.fillStyle="#192b44";c.fillRect(x0,y0,x1-x0,y1-y0);
  for(let j=0;j<=steps;j++){
    const f=low+span*j/steps,x=sx(f);
    if(j<steps)line(c,x+1,y0-3,sx(f+span/steps)-1,y0-3,colors[q?5:j],Math.max(2,font*.19));
    line(c,x,y0,x,y1,"#617691");
    c.fillStyle="#e3eafa";c.textAlign="center";
    if(q||w>410||j%2===0)c.fillText(f.toFixed(1),x,h-font*.25);
  }
  for(let j=0;j<=6;j++){
    const p=q?6-3*j:-20*j,y=sy(p);
    line(c,x0,y,x1,y,"#617691");
    c.fillStyle="#dce7fa";c.textAlign="right";c.fillText(p,x0-4,y+font*.3);
  }
  const bin=(_,i)=>sx(v.fft_start_mhz+v.fft_step_mhz*i);
  c.lineJoin="round";
  if(pressed("hold"))curve(c,v.peak,bin,sy,"#ffe698",Math.max(1,font*.09));
  curve(c,v.spectrum,bin,sy,"#adf2d8",Math.max(1,font*.087));
}
$("spectrum").onpointermove=e=>{
  if(!chart || !view)return;
  const {x0,x1,low,span}=chart;
  const i=Math.round(((e.offsetX-x0)*span/(x1-x0)+low-view.fft_start_mhz)/view.fft_step_mhz);
  const tip=$("cursor");
  tip.hidden=i<0||i>=view.spectrum.length;
  if(!tip.hidden){
    tip.textContent=(view.fft_start_mhz+view.fft_step_mhz*i).toFixed(2)+" MHz　"+view.spectrum[i].toFixed(1)+(view.mode==="qin"?" dB":" dBFS/bin");
    tip.style.left=e.offsetX>x1/2?"8%":"52%";
  }
};
$("spectrum").onpointerleave=()=>{$("cursor").hidden=true;};

function historyPlot(canvas,r,q){
  const {w,h,c}=ctx(canvas);
  for(let i=1;i<4;i++)line(c,i*w/4,0,i*w/4,h,"#536983");
  line(c,0,h/2,w,h/2,"#46607e");
  const y=([,v])=>h*(1-Math.min(.98,Math.max(.02,q?(v-5)/18:(v+100)/105)));
  const x=([t])=>w*(1+t/60000);
  curve(c,r.history,x,y,colors[r.channel-1],Math.max(1.4,h*.045));
  if(r.history.length===1){c.fillStyle=colors[r.channel-1];c.fillRect(w-3,y(r.history[0]),3,3);}
}
function cloud(canvas,r,big=false){
  const {w,h,c}=ctx(canvas), x=w/2,y=h/2,dx=w*(big ? .15 : .23),dy=Math.min(h*.42,dx);
  const font=Math.min(w*.04,h*.14);
  c.font="bold "+font+"px Consolas,monospace";
  if(big){
    for(const n of [-2,-1,1,2])line(c,x+n*dx,0,x+n*dx,h,"#4a637f");
    for(const n of [-1,1])line(c,0,y+n*dy,w,y+n*dy,"#415672");
    c.fillStyle="#d9e4f7";c.textAlign="center";
    c.fillText("-1",x-dx,h-font*.65);c.fillText("1",x+dx,h-font*.65);
    c.fillText("Q",x+font,font*1.1);c.fillText("I",w-font,y-font*.5);
  }
  line(c,0,y,w,y,"#92accc");line(c,x,0,x,h,"#6b819f");
  c.fillStyle=r.live?colors[r.channel-1]:"#d9e1ed";
  c.globalAlpha=big ? .88 : .75;
  const radius=big?Math.max(1.6,font*.127):1.2;
  for(const [re,im] of r.points)c.fillRect(x+re*dx,y-im*dy,radius,radius);
  if(big&&!r.points.length){
    c.fillStyle="#bfcfea";c.fillText(tr("无均衡符号"),x,y-font);
  }
}
function values(id,list){
  $(id).replaceChildren(...(list??["—"]).map(value=>{const span=document.createElement("span");span.textContent=value;return span;}));
}
function detail(r){
  const m=r.last;
  const aside=document.querySelector("aside");
  aside.style.setProperty("--ch",colors[r.channel-1]);
  aside.classList.toggle("expired",!r.live);
  set("selected",ch(r.channel));set("state",r.live?tr("当前记录"):m?tr("历史记录"):tr("无记录"));
  set("mcs",m?"MCS 5　/　BPSK":tr("未解码"));
  set("pointCount",m?tr("均衡去扰后　/　")+r.points.length+tr(" 点"):"—");
  cloud($("cloud"),r,true);
  set("sat",m?.satellite);set("gps",m?.gps);
  const vec=(v,places)=>v?.map((x,i)=>"XYZ"[i]+"  "+x.toFixed(places)).join("\n");
  set("xyz",vec(m?.xyz,1));set("velocity",vec(m?.velocity,2));
  values("geo",m?.subpoint.map((x,i)=>i===2?x.toFixed(2)+" km":x.toFixed(5)));
  values("beam",m?.video_beam.map(x=>x.toFixed(6)));
  set("region",regions.get(m?.video_region) ?? m?.video_region);set("count",r.accepted);set("age",age(r.age_ms));
  set("seq",m?m.source+" "+m.index:null);set("cw",m?.cw);
  $("lab").disabled=!m;
  if($("pair").open)pairDetail(r);
}
function render(v){
  view=v;
  const q=v.mode==="qin", local=v.mode==="local";
  const selected=fixed||v.selected;
  set("live",local?"—":v.live);
  set("instant","T + "+sec(v.elapsed_ms));
  set("snap",v.snapshots);set("tested",v.tested);set("accepted",v.accepted);set("missed",v.missed);set("rejected",v.rejected);
  set("time",sec(v.elapsed_ms));set("duration",sec(v.duration_ms));
  $("seek").value=v.elapsed_ms;
  $("previous").disabled=v.snapshots<=v.first_snapshot;
  $("next").disabled=v.snapshots>=v.last_snapshot;
  spectrum(v);
  v.channels.forEach((r,i)=>{
    const p=rows[i],m=r.last;
    p.row.setAttribute("aria-pressed",String(selected===r.channel));
    p.row.classList.toggle("live-row",r.live);
    p.row.title=ch(r.channel)+" · RF "+r.rf_mhz.toFixed(4)+tr(" MHz · 点击固定详情");
    p.if.textContent=r.if_mhz.toFixed(1);
    p.level.textContent=r.level==null?"—":r.level.toFixed(q?1:0);
    p.sat.textContent=m?.satellite??"--";
    p.age.textContent=m?(r.live?tr("▪ 当前  "):tr("已过期  "))+age(r.age_ms):local?tr("仅功率"):q?tr("未录制"):tr("未接收");
    p.stamp.textContent=m?.gps??"GPS　--";
    historyPlot(p.history,r,q);
    cloud(p.mini,r);
  });
  detail(v.channels[selected-1]);
}

function pairDetail(r){
  const m=r.last,p=m?.pair;
  if(!p){set("pairFrame",tr("该信道无可用广播"));set("pairResult","—");return;}
  set("pairFrame",ch(r.channel)+"　"+m.source+" #"+m.index+tr("　卫星 ")+m.satellite+"　GPS "+m.gps+" s");
  const shown=[
    [tr("几何距离差"),p.true_delta_m.toFixed(4)+" m"],
    [tr("模拟到达时差"),p.observed_tdoa_ns.toFixed(4)+" ns"],
    [tr("钟差等效距离误差"),p.time_error_mm.toFixed(3)+" mm"],
    [tr("当前载波波长"),p.wavelength_mm.toFixed(3)+" mm"],
    [tr("含整周偏差的相位距离误差"),p.phase_error_mm.toFixed(3)+" mm"],
    [tr("复位日志检查"),p.reset_ok.map((ok,i)=>"AB"[i]+(ok?tr(" 一致"):tr(" 拒绝"))).join("　"),p.reset_ok.includes(false)],
    [tr("绝对整周起点"),tr("未验证")]
  ];
  $("pairResult").replaceChildren(...shown.map(([k,v,error])=>{
    const row=document.createElement("div"), b=document.createElement("b");
    b.textContent=v;
    if(error)b.className="error";
    row.append(k,b);return row;
  }));
}
function choose(n){
  fixed=n;
  $("cycle").setAttribute("aria-pressed",String(!fixed));
  set("cycle",fixed?tr("固定"):tr("轮显"));
  render(view);
}
function position(ms,ordinal=0){
  index=ordinal;
  render(index?monitor.snapshot(index,...pairArgs):monitor.view(ms,...pairArgs));
}
function status(on){
  playing=on&&view.duration_ms>0;
  origin=performance.now()-view.elapsed_ms/Number($("rate").value);
  set("play",playing?tr("Ⅱ 暂停"):tr("▶ 播放"));
  set("screenStatus",playing?tr("▪ 仿真回放"):tr("Ⅱ 已暂停"));
  $("play").classList.toggle("paused",!playing);
  $("play").disabled=view.duration_ms===0;
}
function animate(now){
  if(playing && now-tick>=48){
    const elapsed=Math.max(0,Math.floor((now-origin)*Number($("rate").value)));
    if(elapsed>=view.duration_ms){
      if(pressed("loop")&&view.elapsed_ms===view.duration_ms){position(0);origin=now;}
      else{position(view.duration_ms);if(!pressed("loop"))status(false);}
    }else position(elapsed);
    tick=now;
  }
  requestAnimationFrame(animate);
}
function openMode(mode,next,ms=0){
  monitor?.free();
  monitor=next;
  currentMode=mode;
  document.body.dataset.mode=mode;
  $("mode").value=mode;
  fixed=0;
  $("cycle").setAttribute("aria-pressed","true");set("cycle",tr("轮显"));
  const q=mode==="qin",local=mode==="local";
  $("weakChannels").disabled=q||local;
  $("seek").max=monitor.duration_ms();
  set("source",[tr("混播仿真"),tr("八路仿真"),tr("实测单路"),tr("本地功率")][names.indexOf(mode)]);
  set("spec",q?tr("CH 06　/　31848　/　1009 帧"):"2 GHz　/　1228.8 MHz　/　2.4576 GS/s");
  set("fft",q?tr("相对 dB　/　1024 点　/　240 MHz"):"dBFS/bin　/　FFT 2048　/　1.2 MHz");
  set("unit",q?"dB":"dBFS");
  set("historyTitle",q?tr("SINR 历史"):tr("功率历史"));
  set("spectrumTitle",q?tr("均衡符号谱"):tr("中频频谱"));
  $("cursor").hidden=true;
  position(ms);
  status(!$("settings").open);
}
function mix(mode,ms){
  openMode(mode,new wasm.DownlinkMonitor(mode,mode==="qin"?0:weak),ms);
}
function step(delta){
  status(false);
  const n=view.snapshots+delta;
  if(n>=view.first_snapshot&&n<=view.last_snapshot)position(0,n);
}
$("previous").onclick=()=>step(-1);
$("next").onclick=()=>step(1);
$("seek").oninput=()=>{status(false);position(Number($("seek").value));};
$("play").onclick=()=>{
  if(!playing&&view.elapsed_ms===view.duration_ms)position(0);
  status(!playing);
};
$("rate").onchange=()=>status(playing);
$("loop").onclick=()=>toggle("loop");
$("hold").onclick=()=>{toggle("hold");spectrum(view);};
$("cycle").onclick=()=>choose(fixed?0:view.selected);
$("cycle").title=tr("切换自动轮显与固定信道");
$("full").onclick=async()=>{
  if(document.fullscreenElement)await document.exitFullscreen();
  else await document.documentElement.requestFullscreen();
};
$("screenStatus").onclick=()=>document.exitFullscreen();
document.addEventListener("fullscreenchange",()=>{
  set("full",document.fullscreenElement?tr("退出全屏"):tr("全屏"));
  if(document.fullscreenElement)document.activeElement?.blur();
  if(view)render(view);
});
function dialog(id){
  resume=playing;status(false);$(id).showModal();
  if(id==="pair")detail(view.channels[(fixed||view.selected)-1]);
}
$("lab").onclick=()=>dialog("pair");
$("options").onclick=()=>dialog("settings");
document.querySelectorAll("[data-close]").forEach(b=>b.onclick=()=>b.closest("dialog").close());
document.querySelectorAll("dialog").forEach(d=>d.onclose=()=>status(resume));
$("mode").onchange=()=>{
  const mode=$("mode").value;
  if(mode==="local"){
    $("mode").value=currentMode;
    dialog("settings");$("file").focus();
  }else mix(mode);
};
$("checks").onchange=()=>{
  weak=0;
  for(const input of $("checks").querySelectorAll(":checked"))weak|=Number(input.value);
  mix(currentMode,view.elapsed_ms);
};
$("import").onclick=async()=>{
  const file=$("file").files[0],cadence=$("cadence").valueAsNumber;
  set("fileError","");
  if(!file||file.size>600*8192||!file.size||file.size%8192!==0||!Number.isInteger(cadence)||!$("cadence").checkValidity()){
    set("fileError",tr("请选择 1–600 个完整的 8192 字节块，间隔为 1–1000 整毫秒。"));return;
  }
  try{
    const bytes=new Uint8Array(await file.arrayBuffer());
    if(!$("settings").open)return;
    openMode("local",wasm.DownlinkMonitor.local(bytes,cadence));
    resume=true;$("settings").close();
  }catch(e){set("fileError",String(e));}
};
const fields=["baseline","skew","turns"].map($);
function recalc(){
  if(fields.some(f=>!f.value||!f.checkValidity())){
    set("pairResult",tr("请输入 0–100000 m、±1000 ns 和 ±10 整周范围内的参数。"));return;
  }
  pairArgs=fields.map(f=>f.valueAsNumber);
  position(view.elapsed_ms,index);
}
fields.forEach(f=>f.oninput=recalc);
document.querySelectorAll("[data-skew]").forEach(b=>b.onclick=()=>{
  $("skew").value=b.dataset.skew;$("turns").value=b.dataset.turns;recalc();
});
$("export").onclick=()=>{
  const data={version:wasm.version(),mode:currentMode,selected_channel:fixed||view.selected,
    attenuation_mask:currentMode==="qin"||currentMode==="local"?0:weak,
    units:currentMode==="qin"?"normalized dB / SINR dB":"dBFS/bin / dBFS",
    timing:"GPS payload tags. Station pairs and video beam labels are scenario inputs only.",
    attribution:"Qin et al. 2026, doi:10.1038/s44459-026-00075-6 CC BY 4.0, normalized symbol subset",
    ...view,receiver_fix:view.receiver_fix??null};
  const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
  const link=document.createElement("a");link.download="leosop-"+currentMode+"-"+view.snapshots+".json";
  link.href=url;link.click();setTimeout(()=>URL.revokeObjectURL(url),5000);
};
document.addEventListener("keydown",e=>{
  if(!view||document.querySelector("dialog[open]")||e.target.matches("input,select,button,a")||e.ctrlKey||e.altKey||e.metaKey)return;
  if(e.code==="Space")$("play").click();
  else if(e.key==="ArrowRight")step(1);
  else if(e.key==="ArrowLeft")step(-1);
  else if(/^[1-8]$/.test(e.key))choose(Number(e.key));
  else return;
  e.preventDefault();
});
window.addEventListener("resize",()=>{if(view)render(view);});
try{
  wasm=await loadWasm();
  mix("video");
  $("loading").hidden=true;
  requestAnimationFrame(animate);
}catch(e){
  set("loading",tr("接收机加载失败，请刷新页面。")+String(e));
}
