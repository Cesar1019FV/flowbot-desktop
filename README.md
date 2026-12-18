# FlowBot

Convierte un **archivo de audio** en un vídeo de imágenes sincronizadas:

1. transcribe el audio con timestamps por palabra (Whisper local),
2. corta el audio en imágenes con IA (una idea por imagen) y duración exacta en frames,
3. genera un **prompt en inglés** por imagen con IA (cualquier API compatible con OpenAI),
4. genera las imágenes en **Google Flow** (automático) o te las pide por lotes (manual),
5. exporta **ZIP**, monta el **vídeo con el audio** (con subtítulos animados si los eliges) y redacta **descripción + keywords SEO**.

El vídeo **solo se renderiza cuando pulsas el botón**: una sola pasada con los frames exactos del guion, el audio y el zoom suave que el guion elige para cada imagen.

## Requisitos

- Python 3.10+ (Tkinter incluido en la instalación oficial)
- Node.js 22+ (flow-mcp lo necesita)
- Chrome o Edge (navegador del sistema; no se descarga Chromium)
- ffmpeg y ffprobe en el `PATH` → `winget install Gyan.FFmpeg`
- Una API compatible con OpenAI para los prompts

## Instalación (Windows)

### 1. Clonar el repositorio

```bat
git clone https://github.com/Cesar1019FV/flowbot-desktop.git
cd flowbot-desktop
```

### 2. Arrancar

```bat
start.bat
```

La primera vez, `start.bat`:

1. crea `.venv`;
2. instala `requirements.txt`;
3. crea `.env` desde `.env.example` si no existe;
4. instala `flow-mcp/node_modules` si faltan;
5. compila `flow-mcp/dist` si falta;
6. avisa si Flow no tiene sesión de Google;
7. abre la app.

### 3. Configurar la IA

Edita `.env` (o usa los campos de **5 · Imágenes**):

```ini
OPENAI_BASE_URL=https://ollama.com/v1
OPENAI_API_KEY=tu-clave
OPENAI_MODEL=gemma4:31b
```

El orden de prioridad es `.env` → `settings.json` → `src/config.py`.

### 4. Iniciar sesión en Flow (una sola vez)

```bat
cd flow-mcp
npm run login
```

Se abre Chrome con el perfil propio de flow-mcp. Inicia sesión con tu cuenta de
Google y abre un proyecto. La sesión queda en
`%USERPROFILE%\.flow-mcp\chrome-profile`; no se guarda ninguna contraseña.

### 5. Comprobar

```bat
start.bat --check
```

Todo debe salir `[OK]`. La IA aparecerá como `AVISO` si aún no has puesto la
API key.

> Guía completa en inglés: [GUIDE_INSTALLATION.md](GUIDE_INSTALLATION.md).

### Instalación manual (opcional)

Si prefieres no usar `start.bat`:

```bat
py -3 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
cd flow-mcp
npm install
npm run build
npm run login
cd ..
.venv\Scripts\python src\app.py
```

`requirements-align.txt` es opcional: instala WhisperX para alinear las palabras
con más precisión. La app funciona sin él.


## La ventana, en 6 pasos

| Pestaña | Qué hace |
|---|---|
| **1 · Audio** | Eliges el **archivo de audio** (lo que se escucha y se transcribe), la **carpeta del proyecto** (donde se guardan guion, imágenes y vídeo) y el **título del vídeo** (opcional, contexto para prompts y SEO). Al elegir un audio, la carpeta se propone en su ubicación; puedes cambiarla y se respeta. Ajustas idioma, modelo Whisper, FPS y formato. |
| **2 · Referencia** | Activa o desactiva **«Usar personaje fijo»** y sube entre **5 y 10 imágenes de referencia** (rango configurable con `FLOWBOT_MIN_REFERENCE_IMAGES` y `FLOWBOT_MAX_REFERENCE_IMAGES`). Con personaje, una imagen ya hecha aporta la identidad (no se regenera) y las referencias anclan estilo y escenografía. Sin personaje, las referencias anclan estilo, paleta, iluminación y escenografía (lugares, objetos y elementos recurrentes) sin obligar a un protagonista. La IA las analiza juntas para escribir el **patrón base** (rasgos, técnica, paleta, luz y regla de paleta similar) y los **prompts en inglés**. Cada proyecto tiene su `reference.<ext>` (personaje opcional) y sus `styles/style-NN.<ext>` (entre 5 y 10 referencias; no se puede bajar del mínimo); **Quitar seleccionadas** borra las que sobren y desactivar el personaje conserva su imagen pero no la usa. Incluye **Probar visión** para comprobar que el modelo las ve. |
| **3 · Guion** | Tabla de imágenes con tipo, efecto, inicio, fin y duración exacta en frames. La IA elige por escena **zoom in**, **zoom out** o quieto, y la fuerza del movimiento se adapta a los segundos de esa imagen. Revisa que cada fila cuente una idea; puedes rehacer el guion con IA sin volver a transcribir. |
| **4 · Prompts** | Genera un **patrón base** desde la referencia y un **prompt en inglés por escena**. Dos pestañas: **Por escena** (texto, tipo, efecto y prompt; edita uno a mano o regenéralo con IA) y **Bloques** (20 escenas con la instrucción de Flow, con *Copiar* y *Exportar*). El **título del vídeo** de la pestaña 1 se usa como contexto temático; nunca se escribe dentro de la imagen. Los prompts sin cambios se reutilizan: regenerar solo reescribe lo que cambió. |
| **5 · Imágenes** | Proveedor OpenAI, lote fijo de 20 y **Generar en Flow**. |
| **6 · Salida** | **Crear ZIP**, **Obtener vídeo con audio** (solo al pulsarlo, con los **subtítulos** que elijas) y **Generar SEO**. El SEO usa el título del vídeo como enfoque. |

Detalles que conviene saber:

- **Audio**: es la entrada del producto; no hace falta vídeo. Se normaliza a WAV mono 16 kHz.
- **Carpeta del proyecto**: una carpeta por vídeo. Ahí viven `project.json`, `input.<ext>`, `audio.wav`, `transcript.json`, `reference.<ext>` (personaje opcional), `styles\style-NN.<ext>` (entre 5 y 10 imágenes de referencia), `prompts_bloque_01.txt`… (si exportas), `images/`, `video.mp4`, `video.srt` (si lo pides), `images.zip` y `seo.txt`.
- **Referencias**: el personaje (solo si `use_character` está activo) y entre **5 y 10 imágenes de referencia** (rango configurable en `.env`) se envían al modelo de visión como base64 (png/jpg/jpeg/webp) en una sola llamada. La app genera un **patrón base** con los rasgos del personaje (si existe), el estilo, la técnica, la paleta, la luz, la escenografía y el render de las referencias, siempre pidiendo una **paleta de colores similar** en todas las imágenes; ese patrón se repite al inicio de cada prompt. Con `FLOW_MCP_STYLE_REFS=1` el personaje (`host`, si está activo) y las referencias (`ref-1…N`) se suben en una sola petición en lote, se adjuntan al agente de Flow una vez y se reutilizan con `asset:`; las referencias anclan estilo, paleta y escenografía sin copiar poses ni composición, y sin personaje fijo el agente decide qué referencias encajan en cada escena.
- **Bloques de prompts**: cada bloque cubre **20 escenas**, empieza con la instrucción para Flow y contiene una línea `s001: prompt` por imagen. El patrón base va dentro de cada línea. Con 100 imágenes salen 5 bloques; con 103, 6 (20 × 5 + 3); con 300, 15. El último bloque absorbe el resto.
- **Prompts por escena**: la IA recibe el tipo de escena (`hook`, `list`, `number`, `question`, `contrast`…) y el motivo del corte, y elige el encuadre en consecuencia. Un prompt sin cambios se reutiliza: editar una escena solo reescribe esa escena y sus vecinas, sin volver a llamar a la IA para las demás.
- **Formato**: los prompts terminan en `16:9 horizontal` o `9:16 vertical` según el formato del proyecto.
- **Cantidad de escenas**: el sistema no tiene un tope fijo; hace `techo(escenas / 20)` bloques. Un vídeo de 10 min con escenas de 2–5 s son 120–300 escenas.
- **Parar**: durante la generación de prompts, *Parar* termina el bloque de 20 en curso y se detiene; no guarda prompts parciales.
- **Texto en la imagen**: se permite texto en inglés cuando forma parte de la escena (carteles, pantallas, etiquetas), corto y bien escrito. Nunca captions, logos, marcas, watermarks ni texto basura.
- **FPS**: 60 por defecto (más fluido, render más lento). 30 es la alternativa rápida.
- **Whisper**: `small` por defecto. `large-v3` es **el más potente** (lento y mucha RAM); `tiny` es el más rápido. Puedes escribir cualquier modelo de faster-whisper. La **alineación opcional con WhisperX** mejora los tiempos por palabra.

Por defecto Whisper usa **CPU (int8)**, que funciona en cualquier PC (medido: 80 s de audio con `small` → ~24 s). La transcripción corre en un **proceso aparte con timeout**, así que *Parar* la cancela de verdad y un cuelgue nativo no bloquea la ventana.

GPU opcional (requiere CUDA 12 + cuBLAS + cuDNN en el `PATH`):

```powershell
$env:FLOWBOT_WHISPER_DEVICE = "cuda"
$env:FLOWBOT_WHISPER_COMPUTE = "float16"
```

Si faltan esas DLL, la app lo detecta, avisa y cae a CPU automáticamente.

La primera transcripción descarga el modelo Whisper (`base` ≈145 MB, `small` ≈480 MB). Es solo una vez.

### Alineación de palabras (WhisperX, opcional)

La app transcribe con faster-whisper. Para ajustar el inicio y el fin de cada palabra con un modelo wav2vec2, instala WhisperX en el `.venv`:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-align.txt
```

- Corre en **CPU** por defecto; `numba` acelera la alineación.
- La primera vez descarga el modelo base (~360 MB); queda en `%USERPROFILE%\.cache\torch`.
- Para el modelo grande: `FLOWBOT_ALIGN_MODEL=WAV2VEC2_ASR_LARGE_LV60K_960H` (más lento).
- La app incluye `tools/nltk_data` (`punkt_tab`) para que WhisperX no dependa de la descarga de NLTK.
- Si WhisperX no está instalado o falla, se usan los timestamps de faster-whisper y se avisa en el log.
- `python src/app.py --check` muestra `Alineación WhisperX: instalada`.

## Proyectos y memoria de la interfaz

**Cada carpeta es un proyecto independiente.** Todo lo del proyecto vive dentro: `project.json`, `input.<ext>`, `audio.wav`, `transcript.json`, `reference.<ext>`, `styles/`, `images/`, `video.mp4`, `images.zip` y `seo.txt`. Puedes mover o copiar la carpeta y se abre igual, sin rutas externas.

En `%LOCALAPPDATA%\FlowBot\ui.json` solo se guarda la configuración de la interfaz (audio, carpeta, idioma, Whisper, FPS, formato, título, proveedor, estilo, pestaña y tamaño de ventana) y la última carpeta. Las referencias no se cachean: viven en cada proyecto.

- Al abrir la app se carga la última carpeta si tiene `project.json`.
- Para abrir otro proyecto: pestaña **1 · Audio** → **Carpeta** → **Elegir…**. Si tiene `project.json`, se carga solo.
- Para crear uno nuevo: elige un audio y una carpeta vacía, y pulsa *Transcribir y planificar*. Al elegir el audio, la carpeta se propone en su ubicación; si luego la cambias, se queda la tuya.
- Si eliges una carpeta vacía, la app descarga el proyecto actual (sin borrar nada) y avisa.
- Las **referencias** y el modo con/sin personaje son del proyecto: al cambiar de carpeta no se arrastran las del anterior. **Quitar** borra el archivo de `reference.*` o de `styles/`; desactivar «Usar personaje fijo» conserva `reference.*` pero deja de usarlo y enviarlo a Flow.
- La **API key** no se guarda en `ui.json`; sigue en `settings.json`/`.env`.
- No hay lista de proyectos: la carpeta manda.

## El guion lo corta la IA (una idea por imagen)

El reparto ya no usa listas fijas de duraciones. La IA lee las palabras con su
reloj y decide **qué palabras van juntas** en cada imagen; el código mide esos
grupos y corta en la pausa real. La suma de frames es exactamente la del audio,
así que no hay desfase: cada palabra pertenece a una imagen y solo a una.

Rangos fijos del guion (internos; la interfaz ya no los configura):

- 0–30 s: **1–3 s** por imagen, el gancho más rápido del vídeo.
- 30 s–2 min: **1–5 s**, siempre ágil.
- desde 2 min: **3–5 s**.

Los rangos son un objetivo, no una jaula. La IA puede salirse cuando el texto lo
pide: “Abraham, Isaac y Jacob” son tres imágenes de ~1 s aunque estés en el
tramo de 3–5 s; una frase reflexiva de cierre puede llegar a 6 s. Los límites
duros son 0,8 s (parpadeo) y 8 s (imagen muerta); el código fusiona o parte
cualquier corte que los rompa.

Reglas que aplica la IA, entre otras: una idea por imagen, una imagen por
elemento en las enumeraciones, imagen propia para nombres propios y cifras,
pregunta y respuesta separadas, corte antes de “pero / sin embargo”, imagen
nueva al cambiar de escena, y nunca cortar dentro de “artículo + sustantivo”,
“preposición + término” o un nombre compuesto.

La tabla de **3 · Guion** muestra el tipo de cada imagen y el motivo del corte.
**Rehacer guion con IA** vuelve a cortar reutilizando la transcripción (no
espera a Whisper); si la IA falla, se usa el reparto local por pausas y ritmo.

**La última imagen absorbe el silencio final** del audio. Si el audio dura
79,67 s, las imágenes suman 79,67 s exactos y la última se marca como “cola”.

Detalle técnico: la IA devuelve rangos de palabras (`from`/`to`), nunca segundos
ni frames. También elige el efecto de cámara (`none`, `zoom_in`, `zoom_out`),
pero la fuerza del zoom se calcula con los segundos reales de cada imagen y se
desactiva en escenas demasiado cortas. Eso es lo que mantiene la sincronía
perfecta con el audio.

## Subtítulos quemados (opcional)

En **6 · Salida** hay una tarjeta para quemar subtítulos animados estilo TikTok
dentro del vídeo. Los tiempos no se inventan: salen de `transcript.json`, las
mismas palabras con su reloj que ya usa el guion. Por eso **no vuelve a
transcribir, no llama a la IA y no gasta créditos**. Los subtítulos y el zoom
por escena se queman en la misma pasada, así que puedes combinarlos.

| Tipo | Cómo se ve |
|---|---|
| **Karaoke** | El texto se acumula palabra a palabra y la que suena va resaltada (dorado por defecto). Al llenar las líneas, la página se limpia. |
| **Palabra a palabra** | Una sola palabra grande, centrada, visible exactamente su duración. |
| **Bloque de 3-5** | Se ven 3 palabras juntas y se resalta la que se está diciendo. |

Estilos de partida (**TikTok**, **Reels**, **Shorts**) con tamaño, color de
resalte, contorno, líneas, palabras por línea, posición vertical, mayúsculas y
efecto **pop** (la palabra resaltada se hace más grande y no invade a la
siguiente). Un campo vacío usa lo que diga el estilo.

**Ver muestra** pinta cuatro fotos del mismo momento —karaoke, palabra, bloque y
karaoke con pop— sobre una imagen real del proyecto y con las palabras reales de
la transcripción. Se guardan en `%LOCALAPPDATA%\FlowBot\previews\` y cada una
tiene un botón **Usar** que aplica ese tipo a la tarjeta. Pulsar una muestra no
toca el vídeo ni la transcripción.

Con **Exportar también .srt** se escribe `video.srt` junto al vídeo (grupos de 8
palabras), útil para subirlo a YouTube además del texto quemado, y se incluye en
el ZIP.

El texto se dibuja como una capa PNG transparente que entra en **la misma pasada
de ffmpeg** que monta las imágenes: no hay un segundo render ni pérdida de
calidad. Si eliges **Sin subtítulos**, el botón se comporta como antes.

> Base del reparto y del dibujo: **KillerSubtitles**, de Glen Rhodes (MIT).
> Ver *Créditos*.

## Proveedor de IA (compatible con OpenAI)

Cualquier endpoint con el SDK de OpenAI sirve (Ollama Cloud, OpenAI, un proxy…). Se configura de una de estas formas:

1. **`.env`** junto a `start.bat` (recomendado). Copia `.env.example`:

```ini
OPENAI_BASE_URL=https://ollama.com/v1
OPENAI_API_KEY=tu-clave
OPENAI_MODEL=gemma4:31b
```

2. **Campos de la pestaña Imágenes**: se guardan en `%LOCALAPPDATA%\FlowBot\settings.json`.

El orden de prioridad es: `.env` → `settings.json` → valores por defecto de `src/config.py`.
Si no hay key o el modelo falla, la generación se detiene con un error y puedes reintentar; no se rellena con plantilla.

## Conectar Flow con flow-mcp

FlowBot ya no automatiza la interfaz de Flow con Playwright: usa **flow-mcp**
(Node) por su API local. **flow-mcp viene incluido en este repositorio**, creado
por [GTAI-1](https://github.com/GTAI-1/flow-mcp) y publicado con licencia ISC.
No hace falta clonarlo: `start.bat` ejecuta `npm install` y `npm run build` si
faltan. Guía completa:
[`docs/FLOW_MCP_SETUP.md`](docs/FLOW_MCP_SETUP.md) y procedencia del código en
[`docs/flow-mcp-upstream.md`](docs/flow-mcp-upstream.md).

```bat
cd flow-mcp
npm run login          # abre Chrome; inicia sesión y abre un proyecto
```

Para ver el panel del proyecto (sesión, créditos, trabajos):

```bat
cd flow-mcp
npm run studio         # http://127.0.0.1:8787
```

`.env` necesita:

```
FLOW_MCP_DIR=C:\ruta\a\flow-mcp
FLOW_MCP_PORT=8787
```

Prueba de 5 imágenes separadas (no gasta créditos):

```bat
.venv\Scripts\python tools\flow_test.py            REM proyecto de Flow nuevo
.venv\Scripts\python tools\flow_test.py --reuse    REM usa el proyecto abierto
.venv\Scripts\python tools\flow_test.py --clean    REM borra salidas anteriores
```

o doble clic en `tools\flow_test.bat` (deja la ventana abierta al terminar).

Cada ejecución estrena proyecto de Flow: una generación que Flow siguió
haciendo tras interrumpir la tanda anterior no puede descargarse como imagen
nueva. Para volver a reutilizar el proyecto abierto, `FLOW_MCP_FRESH_PROJECT=0`.

Las imágenes las hace el **agente de Flow** (`POST /api/agent`): escribe el guion
y pulsa Start una vez, así que el toggle del agente se queda encendido y no se
tocan modelo, aspecto ni x1. Eso vive en un parche local de flow-mcp
(`docs/flow-mcp-agent-mode.patch`); al actualizar flow-mcp hay que reaplicarlo y
reconstruir (`npm run build`).

## Línea de comandos

```bat
python src/app.py                                  # interfaz
python src/app.py --check                          # diagnóstico
python src/runner.py <carpeta-proyecto> --step all # plan + prompts + SEO + ZIP
python src/runner.py <carpeta-proyecto> --step video
python src/runner.py <carpeta-proyecto> --step images
python src/runner.py <carpeta-proyecto> --step preview  # fotos de muestra
```

`all` **no** genera imágenes en Flow ni renderiza vídeo: esas dos etapas se piden aparte.

## Estructura

```
start.bat · requirements.txt · .env.example · README.md · AGENTS.md
tools/
└─ flow_test.py      prueba de 5 imágenes separadas
docs/
└─ FLOW_MCP_SETUP.md guía de flow-mcp
flow-mcp/            dependencia Node incluida (node_modules y dist no se versionan)
src/
├─ app.py            arranca la ventana
├─ runner.py         orquesta las etapas (también lote)
├─ checks.py         diagnóstico del entorno
├─ config.py         constantes, rutas, .env y ajustes
├─ errors.py         errores tipados con mensaje al usuario
├─ plan/             models · timeline · beats · rhythm · prompts · store
├─ speech/           transcripción con faster-whisper
├─ llm/              base · template · openai_compatible
├─ media/            audio · probe · ffmpeg · stills (render del vídeo)
│                    subs_layout · subs_render (subtítulos) · assets/fonts
├─ export/           ZIP con plan, prompts, SEO y CSV
├─ flow/             service (API flow-mcp) · images · manual
├─ ui/               theme · window · widgets · worker · pages/
└─ tests/            pruebas unitarias
```

Detalle de reglas y fronteras en `AGENTS.md`.

## Pruebas

```bat
.venv\Scripts\python -m unittest discover -s src/tests -t src -v
```

## Problemas comunes

| Síntoma | Causa / solución |
|---|---|
| `No encuentro Chrome` | Instala Google Chrome; flow-mcp lo necesita |
| `ffmpeg no está en PATH` | `winget install Gyan.FFmpeg` y reabre la terminal |
| La transcripción tarda mucho | Usa `base` o `tiny` en vez de `small`/`large-v3` |
| `cublas64_12.dll is not found` | La app debe usar CPU; no pongas `FLOWBOT_WHISPER_DEVICE=cuda` sin CUDA 12 + cuBLAS/cuDNN |
| `LLM_FAILED` / 401 | API key incorrecta o caducada; revisa `.env` o la pestaña Imágenes |
| `model not found` | Usa un modelo disponible en tu proveedor |
| `El servicio de Flow (flow-mcp) no respondió` | Revisa `FLOW_MCP_DIR`, `npm run build` y el puerto 8787 |
| `LOGIN_REQUIRED` | Inicia sesión en la ventana de flow-mcp (`npm run login`) |
| Faltan imágenes al montar | Genera las que faltan o usa el modo manual |
| `Falta Pillow` al abrir la muestra o el vídeo con subtítulos | `pip install -r requirements.txt` (o vuelve a lanzar `start.bat`) |
| El vídeo no cuadra | No cambies los FPS después de crear el plan |

## Aviso

Automatizar Flow puede ir contra los términos de servicio de Google y exponer la cuenta. Usa una cuenta secundaria y respeta los créditos. La app no guarda tu contraseña de Google: la sesión vive en el perfil de flow-mcp (`%USERPROFILE%\.flow-mcp\chrome-profile`).

## Créditos

- **flow-mcp** — creado por [GTAI-1](https://github.com/GTAI-1/flow-mcp) y
  publicado con licencia ISC. Es la pieza que maneja Chrome y Google Flow por su
  API local. Se incluye en `flow-mcp/` con un parche local para el modo agente
  (`docs/flow-mcp-agent-mode.patch`); el mérito del proyecto original es de su
  autor. Procedencia y actualización: `docs/flow-mcp-upstream.md`.
- **KillerSubtitles** — creado por [Glen Rhodes](https://github.com/glenwrhodes/KillerSubtitles)
  y publicado con licencia MIT. El reparto de los subtítulos
  (`src/media/subs_layout.py`) y el dibujo de cada fotograma
  (`src/media/subs_render.py`) son un puerto adaptado de su `layout.py` y
  `renderer.py`: aquí se alimentan de `transcript.json` y se queman en la misma
  pasada que el vídeo. La fuente incluida es **Montserrat ExtraBold**, de Julieta
  Ulanovsky y el Montserrat Project, bajo SIL Open Font License 1.1
  (`src/media/assets/fonts/OFL.txt`).
- **faster-whisper / CTranslate2** — transcripción local.
- **WhisperX** — alineación opcional de palabras (wav2vec2).
- **ffmpeg / ffprobe** — audio, render y montaje.
- **OpenAI SDK** — cliente de cualquier API compatible con OpenAI.
- **Google Flow** — generación de las imágenes.

Gracias a todos ellos por las herramientas que hacen posible FlowBot.
