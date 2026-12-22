# Nexa en Render

## Qué cambió respecto al manual
- n8n usa la imagen oficial sin modificar. FFmpeg, Edge-TTS y las imágenes corren en `nexa-render`, que además publica el MP4 en una URL HTTPS que Meta puede descargar (no hace falta Google Drive).
- Gemini 1.5 Flash → `gemini-3.5-flash-lite`. Llama-3.3 en Groq fue retirado; Groq queda solo para transcribir.
- La métrica `plays` → `views`. La espera fija de Meta → consulta de estado.
- Base de datos: Postgres de Render. Se añadieron los estados `en_proceso` y `error`.

## Instalación
1. Sube esta carpeta a un repositorio **privado** de GitHub.
2. En Render: **New → Blueprint** y elige el repositorio. Completa las variables que pida.
   - `WEBHOOK_URL`: la URL de nexa-n8n, con `/` al final (si aún no la sabes, edítala después y redespliega).
   - `NEXA_BRIEF`: qué vende Nexa, a quién, tono y qué no se debe prometer.
   - `MUSICA_URL` (opcional): enlace directo a un MP3 con licencia de uso. Déjalo vacío si no tienes.
3. Entra a n8n y crea la cuenta de administrador.
4. **Credentials**, crea dos:
   - *Postgres* llamada `Nexa Postgres`: datos internos de `nexa-db`, SSL desactivado.
   - *Telegram API* llamada `Nexa Telegram`: token de BotFather.
   Copia el ID de cada una (aparece en la URL al abrirla).
5. **Settings → n8n API**: crea una API key. En tu computadora, dentro de la carpeta:

       export N8N_URL=https://TU-n8n.onrender.com N8N_API_KEY=... PG_CRED_ID=... TG_CRED_ID=...
       python3 importar.py

   En Windows PowerShell: `$env:N8N_URL="..."` (igual para las demás) y `python importar.py`.
6. Abre **Nexa 00** y ejecútalo una vez.
7. Publica (botón *Publish*) en este orden: 90, 03, 04, 05, 07, 06, 02, 08, 01.

No importes los JSON a mano sin el script: contienen marcadores (`__PG__`, `__WF03__`...) que el script reemplaza.

## Prueba piloto
En cualquier flujo temporal con un nodo Postgres ejecuta:

    INSERT INTO contenidos(objetivo,pilar,titulo,angulo,cta)
    VALUES('alcance','educativo','Prueba','Un error común','Síguenos');

El coordinador avanza una etapa cada 10 minutos. El video llega a Telegram con los botones. **Aprobar publica de verdad** en la fecha programada (o enseguida si no tiene fecha).

Para reintentar una pieza en `error`: `UPDATE contenidos SET estado=etapa WHERE id='...';`
Si falló al publicar, revisa antes en Instagram que no haya salido, para no duplicarla.

## Límites
- Solo publica en Instagram (Reels). Facebook, TikTok y Shorts no están incluidos.
- Necesitas cuenta Instagram Business/Creator y token con `instagram_content_publish` e `instagram_manage_insights`.
- Edge-TTS es un servicio no oficial y puede fallar; Pollinations requiere API key y consume créditos.
- Los videos son accesibles para quien tenga el enlace. El disco de 10 GB hay que limpiarlo de vez en cuando.
- Cualquiera que edite flujos en tu n8n puede leer las variables con claves: no des acceso a terceros.
