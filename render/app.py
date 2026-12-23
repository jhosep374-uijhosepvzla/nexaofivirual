"""Nexa Render: voz (edge-tts), imágenes (Pollinations) y montaje 9:16 (FFmpeg)."""
import asyncio, json, os, re, subprocess, threading, urllib.parse, uuid
from pathlib import Path
import edge_tts, requests
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

MEDIA = Path(os.getenv("MEDIA_DIR", "/data/media")); MEDIA.mkdir(parents=True, exist_ok=True)
BASE = os.getenv("RENDER_EXTERNAL_URL", "http://localhost:10000").rstrip("/")
VOZ = os.getenv("TTS_VOICE", "es-MX-JorgeNeural")
LOCK = threading.Lock()  # un trabajo a la vez para no agotar la memoria
app = FastAPI()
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

@app.get("/health")
def health():
    return {"ok": True}

@app.post("/assets", dependencies=[Depends(auth)])
def assets(job: Assets):
    d = MEDIA / str(job.id); d.mkdir(exist_ok=True)
    with LOCK:
        for i, e in enumerate(job.escenas[:8]):
            imagen(e["prompt_imagen"], d / f"escena_{i}.jpg")
            asyncio.run(edge_tts.Communicate(e["texto"], VOZ).save(str(d / f"voz_{i}.mp3")))
        (d / "escenas.json").write_text(json.dumps(job.escenas[:8], ensure_ascii=False))
    n = len(job.escenas[:8])
    return {"id": str(job.id), "url_audio": f"{BASE}/media/{job.id}/voz_0.mp3",
            "urls_imagenes": [f"{BASE}/media/{job.id}/escena_{i}.jpg" for i in range(n)]}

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
    url, f = os.getenv("MUSICA_URL"), MEDIA / "musica.mp3"
    if url and not f.exists():
        r = requests.get(url, timeout=120); r.raise_for_status(); f.write_bytes(r.content)
    return f if f.exists() else None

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
            dur = duracion(d / f"voz_{i}.mp3") + 0.25
            total += dur
            subtitulos(e["texto"], dur, d / f"sub_{i}.ass", lg is None)
            n = max(1, round(dur * 30))
            fc = ("[0:v]scale=1296:2304:force_original_aspect_ratio=increase,crop=1296:2304,"
                  f"{movimiento(i, n)},ass=sub_{i}.ass,fade=t=in:st=0:d=0.2:color=white[v]")
            entradas = ["-loop", "1", "-framerate", "30", "-i", f"escena_{i}.jpg", "-i", f"voz_{i}.mp3"]
            if lg:
                entradas += ["-loop", "1", "-i", str(lg)]
                fc = fc[:-3] + "[b];[2:v]scale=200:-1[l];[b][l]overlay=44:64[v]"
            run(["ffmpeg", "-y", *entradas, "-filter_complex", fc, "-map", "[v]", "-map", "1:a",
                 "-af", "apad", "-t", f"{dur:.3f}", *enc, f"seg_{i}.mp4"], cwd=d)
        total += cierre(d, enc, lg)
        (d / "lista.txt").write_text("".join(f"file 'seg_{i}.mp4'\n" for i in range(len(escenas))) + "file 'seg_fin.mp4'\n")
        run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "lista.txt", "-c", "copy", "base.mp4"], cwd=d)
        m = musica()
        if m:
            run(["ffmpeg", "-y", "-i", "base.mp4", "-stream_loop", "-1", "-i", str(m), "-filter_complex",
                 "[1:a]volume=0.12[m];[0:a][m]amix=inputs=2:duration=first:normalize=0[a]",
                 "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-movflags", "+faststart", "final.mp4"], cwd=d)
        else:
            run(["ffmpeg", "-y", "-i", "base.mp4", "-c", "copy", "-movflags", "+faststart", "final.mp4"], cwd=d)
        for f in [*d.glob("seg_*.mp4"), d / "base.mp4"]:
            f.unlink()
    return {"id": str(job.id), "url_video_final": f"{BASE}/media/{job.id}/final.mp4?v={uuid.uuid4().hex[:6]}",
            "duracion_seg": round(total, 2)}
