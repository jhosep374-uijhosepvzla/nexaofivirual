"""Escenas de motion graphics (Pillow -> FFmpeg). Plantillas: titulo, chat, pasos, interruptor, tarjetas, foto."""
import math, os, random, re, struct, subprocess, wave
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 30
C = os.getenv("BRAND_COLOR", "95FB0A").lstrip("#")
ACC = tuple(int(C[i:i+2], 16) for i in (0, 2, 4))
BLANCO, TINTA, OSCURO = (255, 255, 255), (16, 24, 20), (10, 16, 13)

def fuente(t, peso="Bold"):
    for p in (f"/app/fonts/Poppins-{peso}.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        if Path(p).exists():
            return ImageFont.truetype(p, t)

def ease(x):  # entrada con rebote suave
    x = max(0.0, min(1.0, x))
    return 1 + 2.4 * (x - 1) ** 3 + 1.4 * (x - 1) ** 2

def fondo(estilo):
    base, luz = [((8, 12, 10), (40, 80, 10)), ((10, 45, 30), (60, 170, 90)), ((236, 244, 238), (255, 255, 255))][estilo]
    g = Image.new("RGB", (108, 192), base)
    ImageDraw.Draw(g).ellipse((-10, 20, 118, 140), fill=luz)
    return g.filter(ImageFilter.GaussianBlur(28)).resize((W, H))

def texto(t, f, color, ancho=900):
    """Capa RGBA con texto centrado y ajustado a varias líneas."""
    lineas = [""]
    for p in str(t).split():
        prueba = (lineas[-1] + " " + p).strip()
        if f.getlength(prueba) > ancho and lineas[-1]:
            lineas.append(p)
        else:
            lineas[-1] = prueba
    alto = int(f.size * 1.2)
    w = int(max(f.getlength(x) for x in lineas)) + 40
    im = Image.new("RGBA", (w, alto * len(lineas) + 30))
    d = ImageDraw.Draw(im)
    for i, x in enumerate(lineas):
        d.text((w / 2, i * alto), x, font=f, fill=color, anchor="ma")
    return im

def chip(t, fill=BLANCO, color=TINTA, tam=48, num=None, ancho=760):
    tx = texto(t, fuente(tam), color, ancho)
    extra = 100 if num is not None else 0
    im = Image.new("RGBA", (tx.width + 50 + extra, tx.height + 30))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, im.width - 1, im.height - 1), 44, fill=fill)
    if num is not None:
        cy = im.height // 2
        d.ellipse((24, cy - 36, 96, cy + 36), fill=OSCURO)
        d.text((60, cy), str(num), font=fuente(40), fill=ACC, anchor="mm")
    im.alpha_composite(tx, (25 + extra, 24))
    return im

def poner(lienzo, capa, cx, cy, p=1.0, sombra=True):
    """Pega una capa centrada; p (0..1) controla la aparición."""
    if p <= 0:
        return
    s = 0.6 + 0.4 * ease(p)
    im = capa.resize((max(1, int(capa.width * s)), max(1, int(capa.height * s))))
    a = im.getchannel("A").point(lambda v: int(v * min(1, p * 2)))
    x, y = int(cx - im.width / 2), int(cy - im.height / 2 + (1 - ease(p)) * 80)
    if sombra:
        lienzo.paste((0, 0, 0), (x + 6, y + 16), a.point(lambda v: v // 4))
    lienzo.paste(im, (x, y), a)

def telefono():
    im = Image.new("RGBA", (600, 960))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, 599, 959), 80, fill=(22, 26, 24))
    d.rounded_rectangle((18, 18, 581, 941), 66, fill=(238, 240, 234))
    d.rounded_rectangle((18, 18, 581, 170), 66, fill=(18, 110, 80))
    d.rectangle((18, 110, 581, 170), fill=(18, 110, 80))
    d.rounded_rectangle((210, 34, 390, 78), 22, fill=(10, 10, 10))
    d.text((60, 125), "Clientes", font=fuente(40), fill=BLANCO, anchor="lm")
    return im

CONECTORES = set("a al con de del el en es la las lo los o para pero por que se si sin su tu tus un una y".split())

def grupos(frase):
    """Grupos de unas 3 palabras que nunca terminan en un conector."""
    g, actual = [], []
    for w in frase.split():
        actual.append(w)
        if len(actual) >= 3 and w.lower().strip("¿?¡!.,;:") not in CONECTORES:
            g.append(actual)
            actual = []
    if actual:
        if g and actual[-1].lower().strip("¿?¡!.,;:") in CONECTORES:
            g[-1] += actual
        else:
            g.append(actual)
    return g

def subtitulo(lienzo, frase, t, dur, claro):
    """Frase pequeña arriba y palabra clave grande en color de marca."""
    g = grupos(frase)
    total = sum(len(" ".join(x)) for x in g) or 1
    ini = 0.0
    for x in g:
        largo = dur * len(" ".join(x)) / total
        if t < ini + largo or x is g[-1]:
            clave = x[-1]  # se respeta el orden de la frase
            resto = " ".join(x[:-1])
            p = (t - ini) / 0.22
            if resto:
                poner(lienzo, texto(resto, fuente(52, "Medium"), (70, 90, 80) if claro else (220, 230, 224)), W / 2, 1480, p, False)
            poner(lienzo, texto(clave, fuente(108), (12, 130, 70) if claro else ACC), W / 2, 1590, p, not claro)
            return
        ini += largo

def plantilla(lienzo, e, t, dur, items, foto):
    tipo = e.get("plantilla", "foto")
    paso = min(0.75, dur * 0.7 / max(1, len(items)))
    ap = lambda i: (t - 0.35 - i * paso) / 0.3   # aparición del elemento i
    flota = lambda i: math.sin(t * 2.2 + i * 1.7) * 10
    titulo = e.get("titulo", "")
    claro = lienzo.getpixel((5, 5))[0] > 150
    if tipo != "foto" and titulo:
        poner(lienzo, texto(titulo, fuente(84), TINTA if claro else BLANCO), W / 2, 330, t / 0.3, False)
    if tipo == "chat":
        poner(lienzo, telefono(), W / 2, 910, t / 0.4)
        for i, m in enumerate(items):
            poner(lienzo, chip(m, (214, 250, 190) if i % 2 else BLANCO, tam=40, ancho=380), 470 + (i % 2) * 140, 700 + i * 165, ap(i))
        n = sum(ap(i) > 0 for i in range(len(items)))
        if n:
            poner(lienzo, chip(str(n), (232, 60, 50), BLANCO, 54), 820, 470, 1)
    elif tipo == "pasos":
        for i, m in enumerate(items):
            m = re.sub(r"^\s*\d+[.)]\s*", "", m)
            hecho = t > 0.35 + (i + 1) * paso
            poner(lienzo, chip(m, ACC if hecho else BLANCO, num=i + 1), W / 2, 560 + i * 190, ap(i))
    elif tipo == "interruptor":
        on = ease((t - dur * 0.4) / 0.35)
        sw = Image.new("RGBA", (460, 240))
        d = ImageDraw.Draw(sw)
        col = tuple(int(a + (b - a) * min(1, max(0, on))) for a, b in zip((150, 156, 152), ACC))
        d.rounded_rectangle((0, 0, 459, 239), 120, fill=col)
        x = 20 + 220 * on
        d.ellipse((x, 20, x + 200, 220), fill=BLANCO)
        poner(lienzo, sw, W / 2, 800, t / 0.3)
        for i, m in enumerate(items[:3]):
            poner(lienzo, chip(m), W / 2, 1060 + i * 140 + flota(i), (t - dur * 0.45 - i * 0.3) / 0.3)
    elif tipo in ("tarjetas", "titulo"):
        if tipo == "titulo":
            poner(lienzo, texto("?", fuente(420), ACC), 790, 880 + flota(0) * 2, t / 0.4, False)
        for i, m in enumerate(items):
            poner(lienzo, chip(m), (420 if i % 2 == 0 else 640), 620 + i * 210 + flota(i), ap(i))
    else:
        if foto:
            z = 1 + 0.12 * t / dur
            marco = foto.resize((int(880 * z), int(1100 * z)))
            x, y = (marco.width - 880) // 2, (marco.height - 1100) // 2
            marco = marco.crop((x, y, x + 880, y + 1100)).convert("RGBA")
            m = Image.new("L", marco.size)
            ImageDraw.Draw(m).rounded_rectangle((0, 0, 879, 1099), 60, fill=255)
            marco.putalpha(m)
            poner(lienzo, marco, W / 2, 780, t / 0.35)
        for i, x in enumerate(items[:2]):
            poner(lienzo, chip(x, ACC), (370 if i == 0 else 690), 330 + i * 960 + flota(i), ap(i))

def efectos(destino, tiempos, dur):
    """Genera un 'whoosh' al entrar y un 'pop' por cada elemento."""
    sr = 48000
    s = [0.0] * int(sr * dur)
    for k in range(int(sr * 0.25)):
        if k < len(s):
            s[k] += random.uniform(-1, 1) * math.sin(math.pi * k / (sr * 0.25)) * 0.07
    for t in tiempos:
        a = int(t * sr)
        for k in range(min(int(sr * 0.09), max(0, len(s) - a))):
            s[a + k] += math.sin(2 * math.pi * (700 - k * 0.09) * k / sr) * math.exp(-k / 900) * 0.25
    with wave.open(str(destino), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(sr)
        f.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, v)) * 32767)) for v in s))

def render_escena(d, i, e, dur, lg, marca, enc):
    items = [str(x)[:34] for x in (e.get("elementos") or [])][:5]
    paso = min(0.75, dur * 0.7 / max(1, len(items)))
    efectos(d / f"fx_{i}.wav", [0.35 + k * paso for k in range(len(items))], dur)
    estilo = 0 if e.get("plantilla", "foto") in ("foto", "titulo") else (1 + i % 2)
    base = fondo(estilo)
    logo = None
    if lg:
        l = Image.open(lg).convert("RGBA")
        l = l.resize((230, int(230 * l.height / l.width)))
        logo = Image.new("RGBA", (270, l.height + 30))
        ImageDraw.Draw(logo).rounded_rectangle((0, 0, 269, l.height + 29), 30, fill=OSCURO)
        logo.alpha_composite(l, (20, 15))
    else:
        logo = chip(marca, OSCURO, ACC, 32)
    ruta = d / f"escena_{i}.jpg"
    foto = None
    if e.get("plantilla", "foto") == "foto" and ruta.exists():
        foto = Image.open(ruta).convert("RGB")
        k = max(880 / foto.width, 1100 / foto.height)
        foto = foto.resize((int(foto.width * k) + 1, int(foto.height * k) + 1))
        x, y = (foto.width - 880) // 2, (foto.height - 1100) // 2
        foto = foto.crop((x, y, x + 880, y + 1100))
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
           "-i", "pipe:0", "-i", f"voz_{i}.mp3", "-i", f"fx_{i}.wav", "-filter_complex",
           "[1:a]apad[v];[v][2:a]amix=inputs=2:duration=longest:normalize=0,loudnorm=I=-16:TP=-1.5[a]",
           "-map", "0:v", "-map", "[a]", "-t", f"{dur:.3f}", *enc, f"seg_{i}.mp4"]
    p = subprocess.Popen(cmd, cwd=d, stdin=subprocess.PIPE)
    for n in range(int(round(dur * FPS))):
        t = n / FPS
        im = base.copy()
        plantilla(im, e, t, dur, items, foto)
        subtitulo(im, e["texto"], t, dur, estilo == 2)
        poner(im, logo, 40 + logo.width / 2, 50 + logo.height / 2, 1, False)
        p.stdin.write(im.tobytes())
    p.stdin.close()
    if p.wait():
        raise RuntimeError(f"FFmpeg falló en la escena {i}")
