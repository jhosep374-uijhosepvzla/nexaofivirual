"""Panel de control Nexa: agentes, publicación, progreso y eventos."""
import os, secrets, time
from datetime import datetime
import psycopg, requests
from psycopg.rows import dict_row
from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

basic = HTTPBasic()

def auth(c: HTTPBasicCredentials = Depends(basic)):
    clave = os.getenv("PANEL_PASSWORD", "")
    if not clave or not secrets.compare_digest(c.password.encode(), clave.encode()):
        raise HTTPException(401, "Clave incorrecta", headers={"WWW-Authenticate": "Basic"})

router = APIRouter(prefix="/panel", dependencies=[Depends(auth)])

def n8n(ruta, metodo="GET", **params):
    r = requests.request(metodo, os.getenv("N8N_URL", "").rstrip("/") + "/api/v1" + ruta,
                         headers={"X-N8N-API-KEY": os.getenv("N8N_API_KEY", "")}, params=params, timeout=30)
    r.raise_for_status()
    return r.json()

def db(sql, args=()):
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row, connect_timeout=10) as c:
        return c.execute(sql, args).fetchall()

def detalle(eid):
    res = (n8n(f"/executions/{eid}", includeData="true").get("data") or {}).get("resultData") or {}
    e = res.get("error") or {}
    nodo = res.get("lastNodeExecuted") or (e.get("node") or {}).get("name", "?")
    return nodo, " · ".join(str(x) for x in (e.get("message"), e.get("description")) if x)[:300]

CONSEJOS = [
    (("unavailable", "503", "overloaded"), "Servicio externo saturado. Espera 15 minutos y pulsa Reintentar."),
    (("429", "too many", "quota"), "Límite de uso alcanzado. Espera o revisa tu cuota o saldo."),
    (("401", "403", "forbidden", "unauthorized", "api key"), "Clave o permiso incorrecto. Revisa la clave de ese servicio en Environment."),
    (("402", "balance", "insufficient"), "Sin saldo. Recarga créditos del servicio."),
    (("chat not found",), "Revisa TELEGRAM_ADMIN_CHAT_ID y pulsa Start en tu bot."),
    (("bad gateway", "502", "timeout", "econn"), "nexa-render no respondió a tiempo. Revisa sus Logs en Render."),
    (("syntax",), "Expresión mal pegada en el nodo. Vuelve a pegarla completa y publica."),
    (("json", "escenas"), "La IA respondió con un formato inválido. Pulsa Reintentar."),
]

def consejo(msg):
    m = msg.lower()
    return next((c for claves, c in CONSEJOS if any(k in m for k in claves)),
                "Copia este error y envíalo para revisarlo.")

def segundos(e):
    try:
        a, b = (datetime.fromisoformat(e[k].replace("Z", "+00:00")) for k in ("startedAt", "stoppedAt"))
        return (b - a).total_seconds()
    except (KeyError, TypeError, AttributeError, ValueError):
        return None

@router.get("/datos")
def datos():
    out = {"agentes": [], "eventos": [], "piezas": [], "avisos": [], "ahora": time.time()}
    try:
        flujos = {w["id"]: w for w in n8n("/workflows", limit=100)["data"]
                  if w["name"].startswith("Nexa") and not w.get("isArchived")}
        ejec = sorted((e for w in flujos for e in n8n("/executions", workflowId=w, limit=5)["data"]),
                      key=lambda e: e.get("startedAt") or "", reverse=True)
        errores = 0
        fallos = {}
        for e in ejec:
            nombre = flujos[e["workflowId"]]["name"]
            estado = e.get("status") or ("success" if e.get("finished") else "error")
            if estado == "success" and "Coordinador" in nombre:
                continue
            ev = {"agente": nombre, "estado": estado, "hora": e.get("startedAt"), "nodo": "", "msg": ""}
            if estado in ("error", "crashed") and errores < 6:
                errores += 1
                ev["nodo"], ev["msg"] = detalle(e["id"])
                ev["consejo"] = consejo(ev["msg"])
                fallos[e["id"]] = ev
            out["eventos"].append(ev)
        for w in sorted(flujos.values(), key=lambda w: w["name"]):
            if not w.get("active"):
                pub = "sin publicar"
            elif w.get("activeVersionId") and w.get("versionId") != w["activeVersionId"]:
                pub = "cambios sin publicar"
            else:
                pub = "publicado"
            ult = next((e for e in ejec if e["workflowId"] == w["id"]), {})
            tiempos = [t for t in (segundos(e) for e in ejec
                       if e["workflowId"] == w["id"] and e.get("status") == "success") if t is not None]
            out["agentes"].append({"id": w["id"], "nombre": w["name"], "pub": pub,
                                   "ultimo": ult.get("status"), "fallo": fallos.get(ult.get("id")), "hora": ult.get("startedAt"),
                                   "dur": tiempos[0] if tiempos else None,
                                   "prom": sum(tiempos) / len(tiempos) if tiempos else None})
    except Exception as e:
        out["avisos"].append(f"No pude leer n8n: {e}")
    try:
        out["piezas"] = db("SELECT id::text, titulo, estado, etapa, error_msg, url_video_final, actualizado::text, extract(epoch FROM actualizado)::float AS t "
                           "FROM contenidos ORDER BY actualizado DESC LIMIT 10")
    except Exception as e:
        out["avisos"].append(f"No pude leer la base de datos: {e}")
    return out

def propio(x_panel: str = Header("")):  # evita que otra web dispare acciones
    if x_panel != "1":
        raise HTTPException(403, "Solicitud no válida")

@router.post("/publicar/{wid}", dependencies=[Depends(propio)])
def publicar(wid: str):
    if not wid.isalnum():
        raise HTTPException(400, "ID no válido")
    n8n(f"/workflows/{wid}/activate", "POST")
    return {"ok": True}

@router.post("/reintentar/{pid}", dependencies=[Depends(propio)])
def reintentar(pid: str):
    db("UPDATE contenidos SET estado=etapa, error_msg=NULL, actualizado=now() "
       "WHERE id::text=%s AND estado='error' AND etapa IS NOT NULL RETURNING id", (pid,))
    return {"ok": True}

@router.get("", response_class=HTMLResponse)
def pagina():
    return HTML

HTML = """<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Nexa · Oficina virtual</title><style>
body{margin:0;padding:16px;background:#0a100d;color:#eef5ef;font:15px system-ui,sans-serif;max-width:1500px;margin:auto}
.col{display:grid;grid-template-columns:minmax(0,1fr) 380px;gap:20px;align-items:start}
aside{position:sticky;top:8px;max-height:95vh;overflow-y:auto}
@media(max-width:850px){.col{grid-template-columns:1fr}aside{position:static;max-height:none}}
#ag{padding-top:18px;gap:22px 10px}.c{position:relative}
.vivo{border:3px solid #ffc247;background:#3a2c05;animation:l .45s infinite alternate}
@keyframes l{from{box-shadow:0 0 0 0 #ffc247;transform:scale(1)}to{box-shadow:0 0 28px 10px #ffc247;transform:scale(1.05);background:#6b5008}}
.nube{position:absolute;top:-22px;right:8px;background:#fff;color:#111;border-radius:30px;padding:7px 16px;font-weight:800;font-size:17px;animation:s .6s infinite alternate}
.nube:after{content:'';position:absolute;bottom:-7px;left:22px;width:14px;height:14px;background:#fff;border-radius:50%}
@keyframes s{to{transform:translateY(-6px)}}
.turno{border:2px dashed #ffc247}
#cr{font:800 26px ui-monospace,monospace;color:#ffc247;margin-left:8px}
h1{font-size:20px;color:#95fb0a}h2{font-size:16px;margin-top:24px}
.g{display:grid;gap:10px;grid-template-columns:repeat(auto-fill,minmax(230px,1fr))}
.c{background:#141d18;border:1px solid #263229;border-radius:12px;padding:12px;overflow-wrap:anywhere;margin-bottom:8px}
.ok{color:#95fb0a}.mal{color:#ff6b5e}.med{color:#ffc247}small{color:#9aab9f}
.b{height:8px;background:#263229;border-radius:4px;margin:8px 0}.b i{display:block;height:8px;border-radius:4px;background:#95fb0a}
button{background:#95fb0a;border:0;border-radius:8px;padding:7px 12px;font-weight:700;cursor:pointer;margin-top:6px}a{color:#95fb0a}
</style><h1>Nexa · Oficina virtual</h1><small id="t"></small>
<div id="av"></div><div class="col"><main><h2>Agentes</h2><div class="g" id="ag"></div><h2>Eventos</h2><div id="ev"></div></main><aside><h2>Producción <span id="cr"></span></h2><small id="cd"></small><div id="pz"></div></aside></div>
<script>
const $=i=>document.getElementById(i);
const h=s=>String(s??'').replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const f=s=>s?new Date(s).toLocaleString('es-VE'):'sin ejecuciones';
const NOMBRE={pendiente:'Esperando al Guionista',guion_listo:'Guion listo, espera al Creador',activos_listos:'Activos listos, espera al Editor',editado:'Video listo: apruébalo en Telegram',aprobado:'Aprobado, espera publicación',publicado:'Publicado',rechazado:'Rechazado',en_proceso:'Trabajando',error:'Falló'};
const PASO={pendiente:10,guion_listo:30,activos_listos:55,editado:75,aprobado:90,publicado:100};
const EST={success:['ok','✔ Tarea completada'],error:['mal','✖ Error'],crashed:['mal','✖ Se detuvo'],running:['med','● En curso'],waiting:['med','● Esperando']};
const est=s=>EST[s]||['med',h(s||'—')];
async function accion(u,p){if(!confirm(p))return;const r=await fetch(u,{method:'POST',headers:{'X-Panel':'1'}});if(!r.ok)alert('No se pudo completar ('+r.status+')');cargar()}
const fallo=v=>v?'<br><span class="mal">Nodo <b>'+h(v.nodo)+'</b>: '+h(v.msg)+'</span><br><span class="med">Qué hacer: '+h(v.consejo)+'</span>':'';
const TURNO={pendiente:' 03 ',guion_listo:' 04 ',activos_listos:' 05 ',aprobado:' 07 '};
const ETAPAS=['pendiente','guion_listo','activos_listos'],NUM=[' 03 ',' 04 ',' 05 '],BASE=[20,120,180];
let foco=null,dur=BASE,desfase=0;
const dt=s=>s==null?'—':s<60?Math.round(s)+' s':Math.floor(s/60)+' min '+Math.round(s%60)+' s';
const reloj=s=>String(Math.floor(s/60)).padStart(2,'0')+':'+String(Math.floor(s%60)).padStart(2,'0');
function elegir(p){const v=p.filter(x=>x.estado!='rechazado');return v.find(x=>x.estado=='en_proceso')||v.find(x=>ETAPAS.includes(x.estado)||x.estado=='aprobado')||p[0]}
const turno=t=>Math.ceil((t+1)/600)*600; // el Coordinador pasa cada 10 minutos
function cuenta(){
 const c=$('cr'),n=$('cd');c.textContent='';n.textContent='';if(!foco)return;
 const e=foco.estado,activo=e=='en_proceso',i=ETAPAS.indexOf(activo?foco.etapa:e);
 if(i<0){n.textContent=e=='editado'?'Video listo, esperando tu aprobación':'';return}
 const ahora=Date.now()/1000+desfase;
 let fin=activo?Math.max(foco.t+dur[i],ahora):turno(ahora)+dur[i];
 for(let k=i+1;k<3;k++)fin=turno(fin)+dur[k];
 const extra=activo&&ahora>foco.t+dur[i];
 c.textContent='⏱ '+reloj(Math.max(0,fin-ahora));
 n.textContent='Aprox. hasta el video de "'+foco.titulo+'"'+(extra?' · este paso tarda más de lo normal (+'+reloj(ahora-foco.t-dur[i])+')':activo?' · paso actual: '+reloj(ahora-foco.t):' · esperando el turno del Coordinador');
}
function estado(a){
 const i=NUM.findIndex(n=>a.nombre.includes(n));let paso=-1;
 if(foco){const e=foco.estado,et=e=='en_proceso'||e=='error'?foco.etapa:e;paso=ETAPAS.indexOf(et);if(paso<0)paso={editado:3,aprobado:4,publicado:5}[et]??-1}
 const j=i>=0?i:a.nombre.includes(' 06 ')?3:a.nombre.includes(' 07 ')?4:-1;
 if(j>=0&&foco&&j==paso){
  if(foco.estado=='en_proceso')return{vivo:true};
  if(foco.estado=='error')return{html:'<span class="mal">✖ Error</span><br><span class="mal">'+h(foco.error_msg)+'</span>'+fallo(a.fallo)};
  return{turno:true,html:'<span class="med">'+(j==3?'⏳ Esperando tu aprobación':'⏳ Es su turno, en espera')+'</span>'};
 }
 if(a.ultimo=='running'&&!a.nombre.includes(' 02 '))return{vivo:true};
 if(j>=0&&j<paso)return{html:'<span class="ok">✔ Tarea completada</span>'};
 if(a.nombre.includes(' 02 ')&&a.ultimo!='error')return{html:'<span class="ok">● Vigilando la cola</span>'};
 if(j<0&&a.ultimo=='error')return{html:'<span class="mal">✖ Error</span>'+fallo(a.fallo)};
 return{html:'<small>En espera</small>'};
}
async function cargar(){
 let d;try{const r=await fetch('/panel/datos');if(!r.ok)throw r.status;d=await r.json()}catch(e){$('t').textContent='Sin conexión con el panel: '+e;return}
 $('t').textContent='● En vivo · '+new Date().toLocaleTimeString('es-VE');
 $('av').innerHTML=d.avisos.map(a=>'<div class="c mal">'+h(a)+'</div>').join('');
 foco=elegir(d.piezas);desfase=d.ahora-Date.now()/1000;
 dur=NUM.map((n,i)=>d.agentes.find(a=>a.nombre.includes(n))?.prom??BASE[i]);
 $('ag').innerHTML=d.agentes.map(a=>{const x=estado(a),manual=a.nombre.includes(' 00 ');const c=a.pub=='publicado'?'ok':a.pub=='sin publicar'?'mal':'med';
  return '<div class="c'+(x.vivo?' vivo':x.turno?' turno':'')+'">'+(x.vivo?'<div class="nube">⚙ Procesando…</div>':'')+'<b>'+h(a.nombre)+'</b><br>'+(manual?'<small>Manual, no se publica</small>':'<span class="'+c+'">● '+a.pub+'</span>')+
  '<br>'+(x.vivo?'<b class="med">Trabajando ahora</b>':x.html)+(a.dur!=null&&!manual?'<br><small>⏱ último '+dt(a.dur)+' · promedio '+dt(a.prom)+'</small>':'')+
  (!manual&&a.pub!='publicado'?'<br><button onclick="accion(\\'/panel/publicar/'+h(a.id)+'\\',\\'¿Publicar la última versión?\\')">Publicar</button>':'')+'</div>'}).join('');
 cuenta();
 $('pz').innerHTML=d.piezas.map(p=>{const e=p.estado,paso=PASO[e=='error'||e=='en_proceso'?p.etapa:e]||0;
  return '<div class="c"><b>'+h(p.titulo)+'</b><br><span class="'+(e=='error'?'mal':e=='publicado'?'ok':'med')+'">'+h(NOMBRE[e]||e)+'</span><div class="b"><i style="width:'+paso+'%"></i></div>'+
  (p.error_msg?'<div class="mal">'+h(p.etapa)+': '+h(p.error_msg)+'</div>':'')+(p.url_video_final?'<a href="'+h(p.url_video_final)+'" target="_blank">Ver video</a> ':'')+
  (e=='error'?'<br><button onclick="accion(\\'/panel/reintentar/'+h(p.id)+'\\',\\'¿Reintentar? Si falló al publicar, revisa antes Instagram.\\')">Reintentar</button>':'')+'</div>'}).join('')||'<small>Sin piezas</small>';
 $('ev').innerHTML=d.eventos.slice(0,30).map(v=>'<div class="c"><span class="'+est(v.estado)[0]+'">'+est(v.estado)[1]+'</span> · <b>'+h(v.agente)+'</b> <small>'+f(v.hora)+'</small>'+
  fallo(v.consejo?v:null)+'</div>').join('')||'<small>Sin eventos</small>';
}
async function ciclo(){try{await cargar()}finally{setTimeout(ciclo,3000)}}
ciclo();setInterval(cuenta,1000);
</script></html>"""
