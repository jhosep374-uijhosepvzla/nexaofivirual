"""Nexa Render: voz (edge-tts), imágenes (Pollinations) y montaje 9:16 (FFmpeg)."""
import asyncio, base64, hashlib, json, os, random, re, subprocess, threading, urllib.parse, uuid
from pathlib import Path
import edge_tts, requests
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import motion
import panel

MEDIA = Path(os.getenv("MEDIA_DIR", "/data/media")); MEDIA.mkdir(parents=True, exist_ok=True)
BASE = os.getenv("RENDER_EXTERNAL_URL", "http://localhost:10000").rstrip("/")
VOZ = os.getenv("TTS_VOICE", "es-MX-JorgeNeural")
LOCK = threading.Lock()  # un trabajo a la vez para no agotar la memoria
app = FastAPI()
app.include_router(panel.router)
app.mount("/media", StaticFiles(directory=MEDIA), name="media")

def auth(x_api_key: str = Header("")):
    if not os.getenv("RENDER_API_KEY") or x_api_key != os.getenv("RENDER_API_KEY"):
        raise HTTPException(401, "API key inválida")

class Assets(BaseModel):
    id: uuid.UUID
    escenas: list[dict]

class Job(BaseModel):
    id: uuid.UUID

def run(cmd, cwd=None):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if p.returncode:
        raise HTTPException(500, p.stderr[-800:])
    return p.stdout

def duracion(f):
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)]))

def imagen(prompt, destino):
    url = "https://gen.pollinations.ai/image/" + urllib.parse.quote(prompt[:900], safe="")
    for intento in range(3):
        r = requests.get(url, params={"model": os.getenv("IMAGE_MODEL", "flux"), "width": 1080, "height": 1920},
                         headers={"Authorization": f"Bearer {os.getenv('POLLINATIONS_API_KEY', '')}"}, timeout=180)
        if r.ok and r.headers.get("content-type", "").startswith("image/"):
            destino.write_bytes(r.content); return
    raise HTTPException(502, f"Pollinations respondió {r.status_code}: {r.text[:200]}")

ESTILO = os.getenv("TTS_STYLE", "alegre y entusiasta, cercano y espontáneo, como contándole algo a un amigo, "
                   "con sonrisa en la voz y ritmo ágil; acento latinoamericano; sin tono de lectura ni de locutor")

def voz_gemini(texto, destino):
    r = requests.post("https://generativelanguage.googleapis.com/v1beta/interactions",
        headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, timeout=120, json={
            "model": os.getenv("TTS_MODEL", "gemini-3.8-flash-tts"),
            "input": [{"type": "user_input", "content": [{"type": "text", "text": texto,
                       "annotations": [{"type": "speech_metadata", "style": ESTILO}]}]}],
            "response_format": {"type": "audio"},
            "generation_config": {"speech_config": [{"voice": os.getenv("GEMINI_VOICE", "Puck")}]}})
    r.raise_for_status()
    audio = [c["data"] for s in r.json()["steps"] if s.get("type") == "model_output"
             for c in s.get("content", []) if c.get("type") == "audio"]
    wav = destino.with_suffix(".wav")
    wav.write_bytes(base64.b64decode(audio[-1]))
    run(["ffmpeg", "-y", "-i", str(wav), "-b:a", "160k", str(destino)])

def voces(escenas, d):
    """Gemini TTS para todo el video; si falla, Edge-TTS para todo (no mezcla voces)."""
    if os.getenv("GEMINI_API_KEY"):
        try:
            for i, e in enumerate(escenas):
                voz_gemini(e["texto"], d / f"voz_{i}.mp3")
            print("Voz: Gemini")
            return
        except Exception as ex:
            print("Voz Gemini falló, uso Edge-TTS:", ex, getattr(getattr(ex, "response", None), "text", "")[:300])
    for i, e in enumerate(escenas):
        asyncio.run(edge_tts.Communicate(e["texto"], VOZ, rate="+10%", pitch="+5Hz").save(str(d / f"voz_{i}.mp3")))

@app.get("/health")
def health():
    return {"ok": True}

@app.post("/assets", dependencies=[Depends(auth)])
def assets(job: Assets):
    d = MEDIA / str(job.id); d.mkdir(exist_ok=True)
    with LOCK:
        for i, e in enumerate(job.escenas[:8]):
            if e.get("plantilla", "foto") == "foto":
                imagen(e["prompt_imagen"], d / f"escena_{i}.jpg")
        voces(job.escenas[:8], d)
        (d / "escenas.json").write_text(json.dumps(job.escenas[:8], ensure_ascii=False))
    n = len(job.escenas[:8])
    return {"id": str(job.id), "url_audio": f"{BASE}/media/{job.id}/voz_0.mp3",
            "urls_imagenes": [f"{BASE}/media/{job.id}/escena_{i}.jpg" for i in range(n) if (d / f"escena_{i}.jpg").exists()]}

def marca(t):
    cs = round(t * 100)
    return f"{cs//360000}:{cs//6000%60:02}:{cs//100%60:02}.{cs%100:02}"

COLOR = os.getenv("BRAND_COLOR", "00E0FF").lstrip("#")
ACENTO = f"&H00{COLOR[4:6]}{COLOR[2:4]}{COLOR[0:2]}"  # ASS usa BGR
MARCA = os.getenv("BRAND_NAME", "Nexa Gadgets VZLA")
CTA = os.getenv("CTA_TEXTO", "Diagnóstico gratuito")
WHATSAPP = os.getenv("CTA_WHATSAPP", "+58 424 128 7054")
WEB = os.getenv("CTA_WEB", "nexagadget.netlify.app")

def cabecera():
    return f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV
Style: S,DejaVu Sans,80,&H00FFFFFF,&H00000000,&H80000000,-1,1,6,3,2,80,80,480
Style: M,DejaVu Sans,42,&H00FFFFFF,&H00000000,&H80000000,-1,1,3,1,8,40,40,70
Style: T,DejaVu Sans,78,&H00FFFFFF,&H00000000,&H80000000,-1,1,3,0,5,70,70,0

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

def limpio(t):
    return re.sub(r"[{}\\]", "", str(t))

def subtitulos(texto, dur, destino, con_marca):
    """Bloques de 3 palabras; la palabra actual se resalta y cada bloque entra con un rebote."""
    p = limpio(texto).split()
    total = sum(len(w) + 1 for w in p) or 1
    t, lineas = 0.0, []
    for i in range(0, len(p), 3):
        bloque = p[i:i+3]
        for j, w in enumerate(bloque):
            fin = t + dur * (len(w) + 1) / total
            txt = " ".join(f"{{\\c{ACENTO}&}}{x}{{\\c&HFFFFFF&}}" if k == j else x for k, x in enumerate(bloque))
            pop = "{\\fscx75\\fscy75\\t(0,140,\\fscx100\\fscy100)}" if j == 0 else ""
            lineas.append(f"Dialogue: 1,{marca(t)},{marca(fin)},S,,0,0,0,,{pop}{txt}")
            t = fin
    if con_marca:  # sin logo.png se muestra el nombre
        lineas.append(f"Dialogue: 0,{marca(0)},{marca(dur)},M,,0,0,0,,{limpio(MARCA)}")
    destino.write_text(cabecera() + "\n".join(lineas) + "\n", encoding="utf-8")

def logo():
    local, url, f = Path(__file__).parent / "logo.png", os.getenv("LOGO_URL"), MEDIA / "logo.png"
    if local.exists():
        return local
    if url and not f.exists():
        r = requests.get(url, timeout=60); r.raise_for_status(); f.write_bytes(r.content)
    return f if f.exists() else None

# Movimientos distintos por escena (on = fotograma actual, n = total)
def movimiento(i, n):
    centro_x, centro_y = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    opciones = [
        (f"1+0.22*on/{n}", centro_x, centro_y),                # acercar
        ("1.22", f"(iw-iw/zoom)*on/{n}", centro_y),            # panorámica a la derecha
        (f"1.25-0.22*on/{n}", centro_x, centro_y),             # alejar
        ("1.22", f"(iw-iw/zoom)*(1-on/{n})", centro_y),        # panorámica a la izquierda
        ("1.22", centro_x, f"(ih-ih/zoom)*(1-on/{n})"),        # subir
    ]
    z, x, y = opciones[i % len(opciones)]
    return f"zoompan=z='{z}':x='{x}':y='{y}':d=1:s=1080x1920:fps=30"

def cierre(d, enc, lg):
    """Pantalla final de 3 segundos con logo, llamada a la acción y WhatsApp."""
    dur = 3
    lineas = [(0.0, 1250, 82, ACENTO, CTA), (0.3, 1390, 66, "&H00FFFFFF", "WhatsApp " + WHATSAPP),
              (0.6, 1500, 46, "&H00BBBBBB", WEB), (0.0, 1050 if lg else 850, 76, "&H00FFFFFF", MARCA)]
    (d / "fin.ass").write_text(cabecera() + "".join(
        f"Dialogue: 0,{marca(t)},{marca(dur)},T,,0,0,0,,{{\\pos(540,{y})\\fs{fs}\\c{c}&\\fad(250,0)}}{limpio(txt)}\n"
        for t, y, fs, c, txt in lineas), encoding="utf-8")
    entradas = ["-f", "lavfi", "-i", "color=c=0x0B0F1A:s=1080x1920:r=30", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    if lg:
        entradas += ["-loop", "1", "-i", str(lg)]
        fc = "[2:v]scale=520:520:force_original_aspect_ratio=decrease[l];[0:v][l]overlay=(W-w)/2:700-h/2,ass=fin.ass[v]"
    else:
        fc = "[0:v]ass=fin.ass[v]"
    run(["ffmpeg", "-y", *entradas, "-filter_complex", fc, "-map", "[v]", "-map", "1:a", "-t", str(dur), *enc, "seg_fin.mp4"], cwd=d)
    return dur

def musica():
    """MUSICA_URL admite varios enlaces separados por coma; elige uno al azar."""
    urls = [u.strip() for u in os.getenv("MUSICA_URL", "").split(",") if u.strip()]
    if not urls:
        return None
    url = random.choice(urls)
    f = MEDIA / f"musica_{hashlib.md5(url.encode()).hexdigest()[:10]}.mp3"
    if not f.exists():
        try:
            r = requests.get(url, timeout=120); r.raise_for_status()
            if "html" in r.headers.get("content-type", ""):
                raise ValueError("el enlace no es público")
            f.write_bytes(r.content)
        except Exception as e:  # el video se genera igual, sin música
            print("Música no disponible:", e)
            return None
    return f

@app.post("/render", dependencies=[Depends(auth)])
def render(job: Job):
    d = MEDIA / str(job.id)
    if not (d / "escenas.json").exists():
        raise HTTPException(404, "Faltan los activos de esta pieza")
    escenas = json.loads((d / "escenas.json").read_text())
    enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-maxrate", "2500k", "-bufsize", "5000k",
           "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2", "-threads", "2"]
    with LOCK:
        total, lg = 0.0, logo()
        for i, e in enumerate(escenas):
            dur = duracion(d / f"voz_{i}.mp3") + 0.15
            total += dur
            motion.render_escena(d, i, e, dur, lg, MARCA, enc)
        total += cierre(d, enc, lg)
        (d / "lista.txt").write_text("".join(f"file 'seg_{i}.mp4'\n" for i in range(len(escenas))) + "file 'seg_fin.mp4'\n")
        run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "lista.txt", "-c", "copy", "base.mp4"], cwd=d)
        m = musica()
        if m:
            run(["ffmpeg", "-y", "-i", "base.mp4", "-stream_loop", "-1", "-i", str(m), "-filter_complex",
                 f"[1:a]volume={float(os.getenv('MUSICA_VOLUMEN', '0.18'))}[m];[0:a][m]amix=inputs=2:duration=first:normalize=0[a]",
                 "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-movflags", "+faststart", "final.mp4"], cwd=d)
        else:
            run(["ffmpeg", "-y", "-i", "base.mp4", "-c", "copy", "-movflags", "+faststart", "final.mp4"], cwd=d)
        for f in [*d.glob("seg_*.mp4"), d / "base.mp4"]:
            f.unlink()
    return {"id": str(job.id), "url_video_final": f"{BASE}/media/{job.id}/final.mp4?v={uuid.uuid4().hex[:6]}",
            "duracion_seg": round(total, 2)}
