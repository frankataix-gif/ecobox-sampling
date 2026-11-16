# -*- coding: utf-8 -*-
"""底部导航：别再让地图/面板滑到它下面，也别让高度依赖单个变量。"""
import io
import sys

sys.stdout.reconfigure(encoding="utf-8")
P = "sampling_helper.html"
raw = io.open(P, encoding="utf-8", newline="").read()
s = raw.replace("\r\n", "\n")
n_edit = 0


def sub(old, new):
    global s, n_edit
    n = s.count(old)
    print("  count=%d  %s" % (n, old.split("\n")[0][:70]))
    assert n == 1, old[:90]
    s = s.replace(old, new, 1)
    n_edit += 1


sub(
    "nav{position:fixed;bottom:0;left:0;right:0;height:var(--navh);background:#fff;border-top:1px solid var(--border);display:flex;align-items:stretch;z-index:50}",
    "nav{position:fixed;bottom:0;left:0;right:0;height:calc(var(--navh,64px) + env(safe-area-inset-bottom));"
    "padding-bottom:env(safe-area-inset-bottom);background:#fff;border-top:1px solid var(--border);"
    "display:flex;align-items:stretch;z-index:50;touch-action:manipulation}")

sub(
    "nav button{position:relative;flex:1;min-width:0;display:flex;align-items:center;justify-content:center;"
    "border:none;background:none;padding:0 0 3px;font-size:15px;color:var(--muted);line-height:1.2;"
    "white-space:nowrap;border-bottom:3px solid transparent}",
    "nav button{position:relative;flex:1;min-width:0;display:flex;align-items:center;justify-content:center;"
    "border:none;background:none;padding:16px 0 15px;font-size:15px;color:var(--muted);line-height:1.2;"
    "white-space:nowrap;border-bottom:3px solid transparent;cursor:pointer;touch-action:manipulation;"
    "-webkit-tap-highlight-color:transparent}")

sub("main{padding:12px;padding-bottom:calc(var(--navh) + 28px);max-width:640px;margin:0 auto}",
    "main{padding:12px;padding-bottom:calc(var(--navh,64px) + env(safe-area-inset-bottom) + 28px);max-width:640px;margin:0 auto}")

sub("bottom:calc(var(--navh) + env(safe-area-inset-bottom));z-index:300;background:var(--warn)",
    "bottom:calc(var(--navh,64px) + env(safe-area-inset-bottom));z-index:300;background:var(--warn)")
sub("bottom:calc(var(--navh) + env(safe-area-inset-bottom));z-index:300;background:#b91c1c",
    "bottom:calc(var(--navh,64px) + env(safe-area-inset-bottom));z-index:300;background:#b91c1c")

sub("#mapwrap{position:relative;height:calc(100vh - 130px);height:calc(100svh - 130px);"
    "border-radius:12px;overflow:hidden;background:#dbe4ee}",
    "#mapwrap{position:relative;height:calc(100vh - var(--navh,64px) - 116px);"
    "height:calc(100svh - var(--navh,64px) - 116px);border-radius:12px;overflow:hidden;background:#dbe4ee}")

sub('''  if(b.dataset.pg==="pg-map"){viewTrip=null;initMap();''',
    '''  if(b.dataset.pg==="pg-map"){viewTrip=null;fitMap();initMap();''')

sub('''/* ============ GPS ============ */''',
    '''/* 地图容器高度：跟着视口和底部导航走，保证不压到导航条下面 */
function fitMap(){
  const w=$("mapwrap");if(!w)return;
  const nav=document.querySelector("nav");
  const navH=nav?nav.getBoundingClientRect().height:0;
  const top=w.getBoundingClientRect().top+(window.scrollY||0);
  const h=Math.max(240,Math.round(window.innerHeight-top-navH-8));
  if(Math.abs(w.getBoundingClientRect().height-h)>1){w.style.height=h+"px";if(map)map.draw()}
}
addEventListener("resize",fitMap);
addEventListener("orientationchange",()=>setTimeout(fitMap,150));

/* ============ GPS ============ */''')

sub('''      <br>上次备份：${lb?new Date(lb).toLocaleString("zh-CN"):"⚠️ 还没导出过"}`;''',
    '''      <br>上次备份：${lb?new Date(lb).toLocaleString("zh-CN"):"⚠️ 还没导出过"}
      <br>底部导航：${navReady()}`;''')

sub('''async function renderHealth(){''',
    '''function navReady(){
  const nav=document.querySelector("nav");
  if(!nav)return "—";
  const bad=[];
  nav.querySelectorAll("button").forEach(b=>{
    const r=b.getBoundingClientRect();
    const hit=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);
    if(!hit||!nav.contains(hit))bad.push(`${b.textContent.trim()}${hit?"被 "+hit.tagName.toLowerCase()+(hit.id?"#"+hit.id:"")+" 挡住":""}`);
  });
  return bad.length?`<span style="color:var(--danger)">⚠️ ${bad.join("，")}</span>`:"✅ 五个都点得动";
}
async function renderHealth(){''')

io.open(P, "w", encoding="utf-8", newline="").write(s.replace("\n", "\r\n"))
print("edits:", n_edit)
