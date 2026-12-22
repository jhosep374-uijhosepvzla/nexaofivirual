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

def subtitulos(texto, dur, destino):
    """Bloques de 4 palabras repartidos según su longitud dentro de la escena."""
    p = re.sub(r"[{}\\]", "", texto).split()
    bloques = [" ".join(p[i:i+4]) for i in range(0, len(p), 4)]
    total = sum(map(len, bloques)) or 1
    t, lineas = 0.0, []
    for b in bloques:
        fin = t + dur * len(b) / total
        lineas.append(f"Dialogue: 0,{marca(t)},{marca(fin)},S,,0,0,0,,{b}")
        t = fin
    destino.write_text("""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, Bold, BorderStyle, Outline, Alignment, MarginL, MarginR, MarginV
Style: S,DejaVu Sans,72,&H0000FFFF,&H00000000,-1,1,5,2,80,80,480

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(lineas) + "\n", encoding="utf-8")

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
        total = 0.0
        for i, e in enumerate(escenas):
            dur = duracion(d / f"voz_{i}.mp3") + 0.25
            total += dur
            subtitulos(e["texto"], dur, d / f"sub_{i}.ass")
            vf = ("scale=1296:2304:force_original_aspect_ratio=increase,crop=1296:2304,"
                  f"zoompan=z='min(zoom+0.0007,1.2)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30,"
                  f"ass=sub_{i}.ass")
            run(["ffmpeg", "-y", "-loop", "1", "-framerate", "30", "-i", f"escena_{i}.jpg", "-i", f"voz_{i}.mp3",
                 "-vf", vf, "-af", "apad", "-t", f"{dur:.3f}", *enc, f"seg_{i}.mp4"], cwd=d)
        (d / "lista.txt").write_text("".join(f"file 'seg_{i}.mp4'\n" for i in range(len(escenas))))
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
