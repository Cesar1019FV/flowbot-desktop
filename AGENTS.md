# AGENTS.md — reglas del proyecto FlowBot

Documento de referencia obligatorio para cualquier persona o agente que modifique este repositorio.
Si una instrucción puntual contradice estas reglas, gana la regla.

## 1. Qué es este proyecto

Aplicación de escritorio en **Python** que convierte un **archivo de audio** en un vídeo de imágenes sincronizadas:

1. transcribe el audio con timestamps (faster-whisper, local),
2. reparte el audio en slots con duración exacta (programación dinámica sobre pausas),
3. genera un prompt **en inglés** por slot (Ollama Cloud con el SDK de OpenAI),
4. genera las imágenes en **Google Flow** a través de **flow-mcp** (Node, Chrome con CDP) o en modo manual,
5. exporta ZIP, renderiza el vídeo con ffmpeg **bajo demanda** (con subtítulos animados si se eligen) y redacta SEO.

FlowBot no expone ningún servidor web; solo consume la API local de flow-mcp. No hay instalador y no hay módulo de login propio: la sesión de Google vive en el perfil de flow-mcp.

## 2. Principios innegociables

1. **La IA decide el corte semántico; el código mide los tiempos.** La IA agrupa palabras (una idea por imagen) y elige el movimiento de cámara (`effect`: `none`, `zoom_in`, `zoom_out`) de cada escena; el código mide segundos y frames, deriva la fuerza del zoom de los segundos de esa imagen, evita zooms en escenas cortas o rachas del mismo movimiento y garantiza la cobertura total del audio y la sincronía. Ningún LLM suma duraciones ni escribe frames.
2. **El vídeo es explícito.** Solo se renderiza con el botón *Obtener vídeo con audio* o `--step video`. Nunca dentro de `all` ni de otra etapa.
3. **Entrada = audio.** No se aceptan vídeos como entrada del plan (aunque ffmpeg podría extraerlos, no es el producto).
4. **Todo lo caro es reanudable.** Una imagen existente (`images/sXXX.png` válida) no se vuelve a generar.
5. **Un archivo = una responsabilidad = una razón para cambiar.**
6. **Dependencias en una dirección:** `ui → runner → {plan, speech, llm, media, export, flow}` → `config/errors`.
7. **Errores tipados con mensaje para humanos.** Nada de `print("error")` ni `except: pass` en lógica.
8. **Nada de estado global mutable** salvo constantes de `config.py`.
9. **La GPU es opt-in.** Whisper usa CPU por defecto; la transcripción corre en un proceso aparte con timeout para que nunca bloquee la UI.
10. **Cada etapa deja traza legible:** muestra del audio, reparto por tramos, primeros slots, lotes de prompts y resultado del SEO.
11. **Cobertura exacta del audio.** Cada palabra pertenece a una imagen y solo a una; la suma de frames es exactamente la del audio y la última imagen absorbe el silencio final.
12. **Flow lo maneja flow-mcp.** Python no automatiza la UI de Flow ni abre su perfil con Playwright: consulta la API local de flow-mcp (`127.0.0.1`).
13. **Cada tanda estrena proyecto de Flow.** Flow sigue generando lo que ya aceptó aunque se cierre la app. Con un proyecto nuevo por tanda (`FLOW_MCP_FRESH_PROJECT=1`), una generación huérfana se queda en el proyecto viejo y no se descarga como imagen recién pedida. La cola de flow-mcp vive solo en memoria (`flow-mcp/src/queue.ts`); no hay archivo de cola que borrar.
14. **Las imágenes van por el agente de Flow.** `POST /api/agent` manda el guion entero: el agente escribe y pulsa Start una vez. El toggle del agente se queda **encendido**. Con `FLOW_MCP_AGENT_SETTINGS=confirm` no se toca el aspecto; el modelo y x1 solo se tocan si se pide un modelo concreto. El flujo principal pide `Nano Banana 2.1` por defecto al empezar (`FLOW_MCP_AGENT_MODEL`, vacío = el que tenga Flow) para evitar la cuota de Nano Banana 3. El **personaje fijo** es opcional (`use_character` en `project.json`): si está activo es una imagen ya hecha que sube el usuario, no se genera ni se redibuja, y se adjunta al compositor como ingrediente `host` en todas las escenas. Desactivarlo conserva la imagen pero no la usa. Las **imágenes de referencia** (entre 5 y 10 por defecto, rango configurable con `FLOWBOT_MIN_REFERENCE_IMAGES` / `FLOWBOT_MAX_REFERENCE_IMAGES`; `style_images` en `project.json`) se adjuntan como `ref-1…N` y anclan estilo, paleta, iluminación y escenografía (lugares, objetos y elementos recurrentes); sin personaje fijo la historia no tiene protagonista obligatorio (`FLOW_MCP_STYLE_REFS`). Todos los prompts piden mantener una paleta de colores similar en todas las imágenes. Personaje y referencias se suben en una sola petición en lote (`/api/upload_assets`, con reintento individual si hace falta) y se reutilizan con `asset:<nombre>`. El prompt principal pide que cada imagen se llame `scene-NN` con su número global de escena; al terminar la generación, flow-mcp envía en la misma sesión un segundo prompt en inglés para renombrar las últimas imágenes generadas a `scene-NN`, espera, verifica los nombres en la rejilla y solo entonces descarga: el nombre manda (nunca se adivina por el título resumen ni por el orden de la rejilla) y, si no se puede verificar, avisa sin mezclar escenas. La descarga es **un solo ZIP** por el menú del proyecto (*More options → Download project*), descomprimido y guardado con el nombre `scene-NN` de cada escena. Si el modelo del agente agota su cuota diaria, flow-mcp pulsa la opción *Switch to … for all N* y sigue. El composer clásico exige apagar el agente, así que no se usa para imágenes. Ese comportamiento es un parche local de flow-mcp (`flow-mcp/src/flow.ts`) guardado en `docs/flow-mcp-agent-mode.patch`; al actualizar flow-mcp hay que reaplicarlo y `npm run build`. La procedencia y el procedimiento están en `docs/flow-mcp-upstream.md`.
15. **Los bloques agrupan siempre 20 escenas.** Cada bloque empieza con la instrucción para el agente de Flow y sigue con una línea `s001: descripción` por escena. El patrón base (descripción fiel de la referencia + estilo + paleta + luz) va dentro de cada línea, no como párrafo aparte. El tamaño es 20 también en la ruta automática de Flow; el último bloque absorbe el resto. El texto en inglés dentro de la imagen está permitido con límites.
16. **La carpeta es el proyecto.** Todo vive dentro de la carpeta del proyecto y `project.json` guarda rutas relativas. Mover o copiar la carpeta no cambia dónde se escribe: al cargarla, esa carpeta manda.
17. **Los subtítulos salen de la transcripción.** El texto quemado se reparte con las palabras y tiempos de `transcript.json`; ningún modelo decide cortes ni escribe frames. Son opt-in, viven en `project.json` y la muestra se pinta fuera del proyecto sin tocar el vídeo ni gastar créditos.
18. **Referencias con o sin personaje fijo.** El personaje es opcional (`use_character`); cambiar el modo invalida patrón base y prompts sin borrar la imagen del personaje. Hay entre 5 y 10 imágenes de referencia por defecto (`style_images`, copias en `styles/`; rango configurable en `config.reference_limits()`), que anclan estilo, paleta, iluminación y escenografía. El mínimo es obligatorio: no se guarda un proyecto ni se avanza con menos. Con personaje activo se usa `host` + `ref-1…N`; sin él solo `ref-1…N` y los prompts no fuerzan un protagonista. Todos los patrones base, prompts y bloques incluyen la regla de mantener una paleta de colores similar entre imágenes.

## 3. Mapa de archivos y responsabilidades

**Raíz del repositorio (solo esto):** `start.bat`, `requirements.txt`, `.env.example`, `README.md`, `AGENTS.md`, `.gitignore`, `tools/` (herramientas), `docs/` y `flow-mcp/` (dependencia Node incluida; su `node_modules/` y `dist/` no se versionan).
**Todo el código de la app vive en `src/`**, incluidos tests.

| Archivo | Responsabilidad única | Puede importar |
|---|---|---|
| `src/app.py` | Arrancar Tkinter, modo `--check` | `ui/window`, `config`, `checks` |
| `src/config.py` | Constantes, rutas, `.env` y preferencias. **Cero lógica de negocio** | stdlib |
| `src/errors.py` | Jerarquía de errores con `code` y `user_message` | stdlib |
| `src/runner.py` | Orquestar etapas y modo lote | todos los módulos de dominio |
| `src/checks.py` | Diagnóstico del entorno | `config`, `llm.base` + stdlib |
| `src/plan/models.py` | `Project`, `ZoneRule`, `Slot`, `Beat`, `Transcript`, `ImagePrompt`, `Seo` | stdlib |
| `src/plan/timeline.py` | Reparto en frames: mide los cortes de la IA y valida cobertura; DP de respaldo | `plan/models`, `plan/rhythm`, `errors` |
| `src/plan/beats.py` | Prompt y llamada a la IA que decide qué palabras van juntas (`beats`) | `llm.base`, `plan/models`, `plan/channel`, `errors` |
| `src/plan/rhythm.py` | Frases y ritmo rápido/normal/lento (heurística de respaldo) | `plan/models` |
| `src/plan/prompts.py` | Patrón base desde la referencia, storyboard por escena, lotes de 20, prompts EN, SEO | `llm.base`, `plan/models`, `plan/channel`, `config` |
| `src/plan/channel.py` | Brief de canal opcional: normaliza y lo inyecta en los sistemas de IA con precedencia de reglas | `plan/models`, `config` |
| `src/plan/blocks.py` | Agrupar prompts en bloques de 20 con la instrucción de Flow | `plan/models`, `config`, `plan/channel` |
| `src/plan/store.py` | Persistencia atómica, personaje opcional, referencias y brief de canal | `plan/models`, `plan/channel`, `config`, `errors` |
| `src/speech/transcribe.py` | Transcripción en proceso aparte; CPU por defecto, GPU opt-in; alineación opcional | `media/audio`, `media/probe` |
| `src/speech/align.py` | Alineación de palabras con WhisperX (opcional) | `whisperx` + stdlib |
| `src/llm/base.py` | Interfaz `LLM`, fábrica, parseo JSON tolerante | `config`, `errors` |
| `src/llm/template.py` | Proveedor sin IA | `errors` |
| `src/llm/openai_compatible.py` | Cualquier API compatible con OpenAI (Ollama Cloud, OpenAI…) | `openai`, `llm.base` |
| `src/media/audio.py` | Normalizar audio y decodificar PCM | ffmpeg, probe |
| `src/media/probe.py` | Metadatos con ffprobe | `config` |
| `src/media/ffmpeg.py` | Ejecutar ffmpeg y parsear progreso | `config`, `errors` |
| `src/media/stills.py` | Render en una pasada con concat, audio y zoom suave por escena (`perspective`) | `config`, `media/ffmpeg`, `errors` |
| `src/media/subs_layout.py` | Palabras + estilo → estados de subtítulo con coordenadas y tiempos | `plan/models`, `config` |
| `src/media/subs_render.py` | PNG por estado, lista del concat, `.srt` y fotos de muestra | `plan/models`, `media/subs_layout`, `config`, `errors` |
| `src/export/zip.py` | ZIP con imágenes, plan, prompts, SEO, CSV | `plan/models` |
| `src/flow/service.py` | Cliente HTTP de flow-mcp y arranque de su servicio | `config`, `errors` + stdlib |
| `src/flow/images.py` | Preparar escenas, adjuntar las referencias, esperar y copiar las imágenes de Flow | `flow/service`, `config` |
| `src/flow/manual.py` | Exportar bloques de prompts (modo manual) | stdlib |
| `src/ui/window.py` | Ventana, pestañas, cola de eventos, carga de la carpeta del proyecto y caché de UI | `ui/*`, `runner`, `plan.store`, `ui.state` |
| `src/ui/state.py` | Caché de configuración de la UI (`ui.json`) | `config` |
| `src/ui/widgets.py` | Widgets reutilizables | `tkinter` |
| `src/ui/worker.py` | Hilo + cola (único lugar con threading) | `errors` |
| `src/ui/pages/*.py` | Una página del asistente por archivo | `ui/widgets`, `runner` |
| `src/tests/*` | Pruebas unitarias | módulos bajo prueba |

## 4. Fronteras tecnológicas (no romper)

| Tecnología | Vive SOLO en | Prohibido en el resto |
|---|---|---|
| `openai` | `src/llm/openai_compatible.py` | resto |
| `faster_whisper` | `src/speech/transcribe.py` | resto |
| `whisperx` / `torch` / `transformers` | `src/speech/align.py` | resto |
| `multiprocessing` | `src/speech/transcribe.py` | resto |
| `subprocess` | `src/media/ffmpeg.py`, `src/media/audio.py`, `src/checks.py`, `src/flow/service.py` | `ui/`, `plan/` |
| `PIL` (Pillow) | `src/media/subs_layout.py`, `src/media/subs_render.py` | resto (`ui/` usa `tk.PhotoImage`) |
| `threading` / `queue` | `src/ui/worker.py` y el `Event` que recibe `runner` | `flow/`, `media/`, `plan/`, `ui/window.py` |
| `tkinter` | `src/ui/` | `flow/`, `media/`, `plan/`, `runner.py` |
| E/S de disco | `src/plan/store.py`, `src/ui/state.py`, `src/media/*`, `src/export/*`, `src/flow/images.py` (copiar la imagen descargada) | `flow/` salvo esa copia |

Regla dura: **`src/runner.py` es el único punto de unión** entre las etapas.

## 5. Contratos que no se cambian sin actualizar a todos sus consumidores

```python
# src/runner.py  (todas las etapas comparten firma)
def plan(work_dir: str, emit: Emit, stop: Stop) -> None
def generate_prompts(work_dir: str, emit: Emit, stop: Stop) -> None
def export_prompts(work_dir: str, emit: Emit, stop: Stop) -> None
def images_flow(work_dir: str, emit: Emit, stop: Stop) -> None
def make_zip(work_dir: str, emit: Emit, stop: Stop) -> None
def generate_seo(work_dir: str, emit: Emit, stop: Stop) -> None
def render_video(work_dir: str, emit: Emit, stop: Stop) -> None   # solo explícito
def regenerate_prompt(job: tuple[str, str], emit: Emit, stop: Stop) -> None  # job = (carpeta, slot_id)
def preview_subtitles(job: tuple[str, dict] | str, emit: Emit, stop: Stop) -> None  # fotos de muestra

# src/ui/worker.py
Worker.start(fn, work_dir); Worker.stop(); Worker.drain() -> list[dict]

# src/plan/timeline.py
plan_timeline(transcript, zones, fps, phrases=None, log=None) -> list[Slot]   # respaldo
from_beats(transcript, beats, zones, fps, log=None) -> list[Slot]             # IA primero

# src/plan/beats.py
propose(project, transcript, llm, log=None, stop=None, on_progress=None) -> list[Beat]
# La IA devuelve rangos de palabras; no escribe segundos.
# BEATS_SYSTEM define las reglas de ritmo (1-3 / 1-5 / 3-5) y de corte.

# src/plan/rhythm.py
rhythm.ensure(project, transcript, log=None) -> list[Phrase]   # heurística de respaldo
rhythm.preferred_seconds(pace, zone) -> float

# src/plan/store.py
save(project); load(work_dir); save_transcript / load_transcript;
# load() usa SIEMPRE work_dir como carpeta del proyecto y reancla las rutas relativas.
image_exists(project, slot); missing_slots(project)
save_reference(project, source, invalidate=False); clear_reference(project, invalidate=True)
set_character_enabled(project, enabled, invalidate=True)   # conserva reference.*, invalida salidas
set_channel_prompt(project, text, invalidate=True) -> bool  # brief por proyecto; invalida patrón, prompts y SEO
save_style_images(project, sources) -> list[Path]; clear_style_images(project, invalidate=True)
import_audio(project, source) -> Path   # copia el audio a input.<ext> dentro del proyecto
# sources: entre el mínimo y el máximo de config.reference_limits() (5–10 por defecto); se copian a styles/style-NN.<ext>

# src/llm/base.py
LLM.json / LLM.text aceptan image=Path | Sequence[Path] | None (visión multi-imagen)

# src/speech/align.py
align_words(segments, audio, language, device, original, log) -> list[dict] | None
cache_suffix() -> str

# src/plan/prompts.py
generate(project, transcript, llm, log=None, on_progress=None, stop=None) -> tuple[str, list[ImagePrompt]]
# str = patrón base (personaje opcional + referencias + estilo + paleta + luz + regla de paleta similar)
# Reutiliza el patrón base y los prompts por huella: solo pide a la IA lo que cambió.
# El payload lleva kind/text y 3 escenas de contexto antes y después del lote.
regenerate_one(project, transcript, llm, slot, log=None) -> ImagePrompt
# stop: comprueba la parada al inicio de cada lote de 20; el lote en curso termina

# src/plan/channel.py
normalise(text) -> str
with_brief(system, project, lang="en") -> str   # inserta el brief antes de la orden JSON
block_sentence(project) -> str                   # contexto para la cabecera de Flow
# El brief (`Project.channel_prompt`, opcional) se añade al guion, estilo, patrón base,
# prompts por escena, bloques y SEO. Si choca con una regla del sistema, manda la regla.

# src/plan/blocks.py
build_blocks(project) -> list[Block]
# 20 fijo por bloque (config.BATCH_SIZE); el último bloque absorbe el resto

# src/media/stills.py
Still(image, frames, label, effect="none")
render(stills, audio, out, fps, size, on_pct, log, overlay=None)
# overlay = lista del demuxer concat con los PNG de subtítulos: se quema en la
# misma pasada, como última rama del filter_complex.
exact_filter(stills, size, overlay=None, fps=60.0) -> str
zoom_amount(still, fps) -> float   # fuerza según los segundos; 0 = quieta

# src/media/subs_layout.py
resolve(style, width, height) -> Resolved
Layout(size, style).states(words, duration) -> list[SubState]
normalise(states, duration) -> list[SubState]   # sin solapes, sin salirse del vídeo

# src/media/subs_render.py
render_states(states, style, size, folder, stop, on_progress) -> list[Path]
overlay_list(path, states, pngs, duration, blank) -> Path
write_srt(words, path) -> Path
preview(background, words, style, size, at) -> list[Sample]   # 4 fotos de muestra

# src/flow/service.py
ensure_server(log=None); status(detailed=False); new_project(title)
project_title(base) -> str
ensure_ready(title, log=None, fresh=False); generate(project, scenes); wait(job_ids, timeout_s)
agent(project, scenes, aspect="16:9")
upload_reference(project, file, label="reference"); upload_references(project, files) -> dict
cancel(job_id); login(timeout_s, log); open_login_window()

# src/flow/images.py  (usa POST /api/agent; FLOW_MCP_AGENT_ONLY=0 vuelve a una por escena)
generate(project_name, items, aspect, stop, log=None, on_progress=None,
         fresh_project=None, agent_model="", agent_references=None) -> list[Path]
# agent_references: [(ruta_imagen, nombre)] que se adjuntan al agente como ingredientes

# src/llm/base.py
LLM.json(system, user, image=None) -> Any ; LLM.text(system, user, image=None) -> str
create(provider, model) -> LLM ; extract_json(text) -> Any

# src/ui/state.py
state.load() -> dict ; state.save(data) -> None
# Cada página expone snapshot() -> dict, restore(data) y (si procede) apply_project(project)
```

### Eventos UI ⇄ runner

```json
{"type":"log","msg":"..."}
{"type":"progress","pct":42.5,"label":"Imagen 3/12"}
{"type":"preview","paths":["..."],"labels":["..."],"modes":["..."],"pop":[true]}
{"type":"error","msg":"...","code":"NO_CREDITS","fatal":true}
{"type":"done","msg":"...","path":"..."}
{"type":"done","msg":"...","paths":["..."]}
{"type":"idle"}
```

Añadir un tipo de evento exige: emitirlo en `src/runner.py`, manejarlo en `src/ui/window._handle` y documentarlo aquí.

## 6. Dónde se toca cada cosa

| Quiero… | Edito |
|---|---|
| Arreglar Flow (selectores, login, Chrome) | actualizar `flow-mcp` (no se toca Python) |
| Cambiar la instalación o puertos de flow-mcp | `.env` (`FLOW_MCP_DIR`, `FLOW_MCP_PORT`) |
| Modo agente (toggle encendido) | `flow-mcp/src/flow.ts` + `docs/flow-mcp-agent-mode.patch` (`npm run build`) |
| Cambiar los rangos de duración por tramo | `src/plan/models.default_zones` (interno; la UI ya no los expone) |
| Cambiar las reglas del guion (ritmo, listas, cifras, nombres) | `src/plan/beats.py` (`BEATS_SYSTEM`) |
| Cambiar el título del vídeo como contexto | pestaña 1 + `src/plan/prompts.py` (`_batch_payload`, `PROMPTS_SYSTEM`, `_fingerprint`, `generate_seo`) |
| Tocar el reparto en frames o la validación de cobertura | `src/plan/timeline.py` (`from_beats`, `plan_timeline`) |
| Cambiar el ritmo de respaldo | `src/plan/rhythm.py` |
| Cambiar cómo se usan el personaje y las referencias en la IA | `src/plan/prompts.py` + `src/llm/openai_compatible.py` |
| Cambiar el patrón base (personaje opcional, referencias, estilo, paleta) | `src/plan/prompts.py` (`BASE_PATTERN_SYSTEM`, `REFERENCES_ONLY_SYSTEM`, `generate_base_prompt`) |
| Cambiar cómo el prompt del canal se inyecta en guion, prompts, bloques y SEO | `src/plan/channel.py` + llamadas en `beats.py`, `prompts.py` y `blocks.py` |
| Cambiar reglas de los prompts | `src/plan/prompts.py` (`PROMPTS_SYSTEM`, `PROMPTS_NO_CHARACTER_SYSTEM`, `PALETTE_RULE`) |
| Editar un prompt a mano o regenerar una escena | pestaña 4 (`Por escena`) + `src/runner.py` (`regenerate_prompt`) |
| Cambiar el formato de los bloques (20 escenas, `s001: …`, instrucción de Flow) | `src/plan/blocks.py` |
| Cambiar el tamaño de lote (hoy 20 fijo) | `src/config.py` (`BATCH_SIZE`); la UI lo muestra en solo lectura |
| Cambiar el proveedor, base URL o modelo por defecto | `.env` o `src/config.py` (`LLM_BASE_URL`, `LLM_MODEL`) |
| Cambiar resolución, fps, CRF | `src/config.py` |
| Cambiar el render o los filtros | `src/media/stills.py` |
| Cambiar la fuerza del zoom o el mínimo de segundos | `src/config.py` (`ZOOM_RATE`, `ZOOM_MIN`, `ZOOM_MAX`, `ZOOM_MIN_SECONDS`) + `src/media/stills.py` (`zoom_amount`) |
| Cambiar qué escenas llevan zoom in/out | `src/plan/beats.py` (`BEATS_SYSTEM`) + `src/plan/timeline.py` (`_local_effect`) |
| Cambiar los tipos de subtítulo o su reparto | `src/media/subs_layout.py` |
| Cambiar el aspecto de los subtítulos (presets, colores, pop) | `src/config.py` (`SUBTITLE_PRESETS`) + `src/media/subs_render.py` |
| Cambiar la muestra de subtítulos | `src/media/subs_render.py` (`preview`) + `src/ui/pages/output.py` |
| Exportar `.srt` | `src/media/subs_render.py` (`write_srt`) |
| Cambiar el resume de imágenes | `src/plan/store.py` |
| Cambiar la ventana o añadir un paso | `src/ui/pages/` + `src/runner.py` |
| Cambiar las referencias del proyecto | `src/ui/pages/reference.py` + `src/plan/store.py` (`save_reference`, `set_character_enabled`, `save_style_images`, `clear_*`) |
| Cambiar o añadir imágenes de referencia | pestaña 2 + `src/plan/store.py` (`save_style_images`, rango de `config.reference_limits()`, 5–10 por defecto) |
| Cambiar cómo se leen las imágenes en el patrón base | `src/plan/prompts.py` (`BASE_PATTERN_SYSTEM`, `REFERENCES_ONLY_SYSTEM`, `_json_with_images`) |
| Cambiar la alineación de palabras | `src/speech/align.py` |
| Añadir un campo que se recuerde | `snapshot()` / `restore()` de la página + defaults de `src/ui/state.py` |
| Cambiar cómo se abre o se descarta un proyecto | `src/ui/pages/input.py` (`_on_folder_commit`) + `src/ui/window.py` (`clear_project`, `_load_project`) |

## 7. Convenciones de código

- **Ejecuta siempre desde la raíz del repo.** `python src/app.py` y `python -m unittest ... -t src` ponen `src/` en `sys.path`; por eso los imports son planos (`import config`, `from plan import store`). No añadas `__init__.py` a `src/`; `src/tests/__init__.py` sí existe para `discover`.
- Python **3.10+**, `from __future__ import annotations` obligatorio.
- Tipos en todas las firmas públicas. `dataclass` para datos; nada de dicts sueltos cruzando módulos.
- Nombres de código en inglés; **interfaz y mensajes de error en español**.
- **Los prompts de imagen siempre en inglés**, aunque el audio esté en español.
- **Los prompts de escena son storyboard**: el texto del slot es un fragmento; usan la historia completa y describen la escena (con personaje fijo actuando o sin protagonista obligatorio según `use_character`), no la línea literal. Todos piden mantener una paleta de colores similar entre imágenes.
- **Los bloques de prompt** usan `s001: descripción` y llevan al inicio la instrucción para Flow; el patrón base de la referencia se repite dentro de cada línea. Siempre **20 escenas por bloque**, también en la ruta automática; el último bloque absorbe el resto.
- **El texto en inglés dentro de la imagen está permitido** (carteles, pantallas, etiquetas): 1–5 palabras, bien escrito y legible. Nunca captions, logos, marcas, watermarks, UI ni texto basura.
- La configuración de IA se resuelve en este orden: `.env` → `settings.json` → `src/config.py`. `config.load_env()` se llama en `app.py` y en el CLI de `runner.py`.
- Funciones privadas con prefijo `_`. Máximo ~50 líneas por función.
- Sin `print()` fuera de `runner._main` y `app.py --check`.
- Los módulos de dominio no muestran diálogos ni escriben en la UI: reciben `log`/`emit` o lanzan `AppError`.
- Un `except` debe ser específico o llevar `# noqa: BLE001` y un motivo.

## 8. Cuándo crear un archivo o una carpeta (y cuándo no)

**Crear archivo nuevo si:**
- la responsabilidad tiene nombre propio y podría testearse aislada;
- el archivo actual supera ~200 líneas y mezcla dos motivos de cambio;
- introduce una dependencia externa nueva (se aísla).

**NO crear archivo si:**
- solo contendría una constante (va a `config.py`);
- solo reexporta símbolos de otro módulo;
- existen dos archivos que siempre se modifican juntos (entonces son uno);
- es una carpeta con un único archivo sin previsión de hermanos.

**Regla de oro:** si dudas entre dos archivos, elige el de responsabilidad más cercana y anótalo aquí.

## 9. Pruebas

- `python -m unittest discover -s src/tests -t src -v` debe pasar **siempre**.
- Lógica pura con test obligatorio: `timeline`, `prompts` (lotes, fallback, keywords), `store`, `stills` (args), `flow/service` y `flow/images` (helpers puros).
- Los tests no arrancan Node, no abren Chrome, no llaman a Flow, no usan la API HTTP ni API keys.
- Para cambios en `media/`, valida con ffmpeg real usando clips/imágenes de `lavfi`.
- Prohibido dejar rutas absolutas de una máquina en tests.

## 10. Prohibiciones explícitas

- ❌ Añadir un servidor HTTP, FastAPI, NiceGUI o cualquier UI web.
- ❌ Añadir login, `storageState`, gestión de contraseñas de Google o `safeStorage`.
- ❌ Empaquetar Chromium o exigir un navegador empaquetado: Flow usa el Chrome instalado.
- ❌ Ejecutar en headless por defecto.
- ❌ Usar `device="auto"` en Whisper: la GPU es opt-in y el CPU es el valor por defecto.
- ❌ Ejecutar la transcripción en el hilo de la UI o sin timeout.
- ❌ Renderizar el vídeo automáticamente al terminar los prompts o el ZIP.
- ❌ Regenerar una imagen cuyo archivo existe y es válido.
- ❌ Dejar que un LLM sume tiempos, escriba frames o reordene el timeline: solo decide qué palabras van juntas.
- ❌ Aceptar un corte que deje palabras sin imagen, duplicadas o desordenadas: la cobertura del audio debe ser exacta.
- ❌ Reimplementar en Python la automatización de Flow: la hace `flow-mcp`.
- ❌ Introducir `asyncio` en la UI o en el runner.
- ❌ Mezclar `threading` dentro de `flow/`, `media/`, `plan/` o `speech/`.
- ❌ Abrir el perfil de Chrome de `flow-mcp` con Playwright o `launch_persistent_context`.
- ❌ Inyectar `cookies.txt` en el perfil de Flow: la sesión se crea con `npm run login`.
- ❌ Exponer la API de flow-mcp más allá de `127.0.0.1` o compartir `~/.flow-mcp/token`.
- ❌ Guardar la API key u otros secretos en `ui.json`: van en `settings.json` o `.env`.
- ❌ Enviar URLs `http(s)` de imagen al modelo de visión: Ollama Cloud solo acepta base64 (`data:image/...;base64,...`).
- ❌ Commitear `cookies.txt` (contiene sesiones), `flow-mcp/node_modules/`, `flow-mcp/dist/`, `flow-mcp-out/` ni `debug/`.

Excepción documentada: el proveedor de IA se configura con `.env`
(`OPENAI_BASE_URL`, `OPENAI_API_KEY`, `OPENAI_MODEL`), con prioridad sobre
`%LOCALAPPDATA%\FlowBot\settings.json`. La API key se guarda en claro si se
escribe en la UI; no es una credencial de Google y no hay gestor de contraseñas.

## 11. Estado en disco

```
%LOCALAPPDATA%\FlowBot\
├─ settings.json             API key y ajustes del proveedor de IA (texto plano)
├─ ui.json                   caché de configuración de la interfaz y última carpeta
├─ previews\muestra_*.png    fotos de muestra de subtítulos (se regeneran)
└─ logs\flow-mcp.log         salida del servicio flow-mcp

<usuario>\.flow-mcp\
├─ chrome-profile\           perfil de Chrome con la sesión de Google (flow-mcp)
└─ token                     token de la API local (no compartir)

<usuario>\flow-mcp-out\
└─ <proyecto>\scene-NN.ext   descargas de flow-mcp

<carpeta del proyecto>\
├─ project.json              plan, frases, ritmo, prompts, SEO, prompt del canal y ajustes
├─ input.mp3 …               copia del audio original (nueva)
├─ transcript.json           palabras con timestamps (caché)
├─ audio.wav                 audio normalizado 16 kHz mono
├─ reference.png …           copia de la imagen del personaje (opcional, activa con use_character)
├─ styles\style-01.png …     entre 5 y 10 imágenes de referencia (estilo y escenografía)
├─ images\s001.png …         una imagen por slot (nombre = id del slot)
├─ prompts_bloque_01.txt …    solo en modo manual (instrucción de Flow + 20 escenas)
├─ video.mp4                 render explícito
├─ video.srt                 solo si pides el .srt; se incluye en el ZIP
├─ images.zip                imágenes + plan + prompts + SEO + CSV
└─ seo.txt                   título, descripción y keywords
```

Las fotos de muestra de subtítulos **no** viven en el proyecto: se escriben en
`%LOCALAPPDATA%\FlowBot\previews\` y se reemplazan cada vez que pulsas *Ver muestra*.

- Ids de slot: `s001`, `s002`… en orden temporal.
- Guardado con `tmp` + `os.replace` (atómico).
- `video.mp4` no se toca hasta que el usuario pulsa el botón o pide `--step video`.

## 12. Checklist antes de dar un cambio por terminado

1. ¿Respeta la dirección de dependencias de §3?
2. ¿Cada tecnología sigue en su módulo (§4)?
3. ¿Los errores nuevos heredan de `AppError` y tienen `code` + mensaje en español?
4. ¿Pasa `python -m unittest discover -s src/tests -t src -v`?
5. ¿`python src/app.py --check` sigue en verde?
6. ¿El render sigue siendo explícito (§2.2)?
7. ¿La IA solo agrupa palabras y el código mide segundos y frames (§2.1)?
7b. ¿Cada palabra cae en una imagen y solo en una, y la suma de frames es la del audio?
8. ¿La transcripción sigue en proceso aparte, con CPU por defecto, timeout y Parar funcional (§2.9)?
9. ¿El campo nuevo se guarda en `ui.json` y se restaura al abrir (§5)?
10. ¿Flow sigue delegado en flow-mcp (sin Playwright en Python) y la sesión no se inyecta con cookies?
11. ¿Actualicé este AGENTS.md si cambió estructura, contrato o regla?
12. ¿El patrón base de la referencia va dentro de cada prompt y cada bloque lleva la instrucción de Flow?
13. ¿El lote es 20 fijo y el último bloque absorbe el resto?
14. ¿El personaje es opcional, se usa como imagen ya hecha (sin generarlo) y las referencias anclan estilo, paleta y escenografía sin forzar un protagonista cuando el modo está desactivado?
15. ¿La carpeta sigue siendo el proyecto y `project.json` no guarda rutas absolutas?
16. ¿El commit sigue Conventional Commits (§13)?
17. ¿Los subtítulos se reparten con `transcript.json`, siguen siendo opt-in en `project.json` y la muestra se escribe fuera del proyecto?
18. ¿El modo sin personaje conserva entre 5 y 10 referencias (rango configurable, sin números fijos), invalida las salidas al alternar y evita mencionar «host character» en prompts y bloques?
19. ¿Todos los patrones base, prompts y bloques piden mantener una paleta de colores similar entre imágenes?
20. ¿La IA elige `effect` por escena, el zoom se calcula con los segundos de esa imagen y sigue funcionando en la misma pasada que los subtítulos?
21. ¿El prompt del canal es opcional por proyecto, se guarda en `project.json`, se aplica al guion, patrón base, prompts, bloques y SEO sin pisar las reglas del sistema y nunca se mete literal en los prompts de imagen?

## 13. Commits (Conventional Commits, in English)

Todos los commits del repositorio usan **Conventional Commits** y se escriben en
**inglés** (asunto y cuerpo). La interfaz y los mensajes de error siguen en
español; los commits no.

```text
<type>(<scope>): <description>
```

Tipos permitidos: `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`,
`build`, `ci`, `chore`, `revert`.

Ámbitos recomendados: `ui`, `plan`, `speech`, `media`, `flow`, `store`, `tools`,
`docs`, `deps`, `repo`.

Reglas:

- Descripción en **inglés**, imperativo, minúscula y sin punto final; máximo 72 caracteres.
- Un commit = un cambio lógico. No mezclar un refactor con un `feat` o un `fix`.
- Cuerpo opcional, también en inglés: explica el porqué, no el qué.
- `BREAKING CHANGE: ...` en el footer si rompe un contrato de §5.
- Documentación sola → `docs`; dependencias → `chore(deps)`.

Ejemplos:

```text
feat(plan): use the video title as prompt and SEO context
fix(flow): upload references before enabling the agent
docs: document installation and flow-mcp credits
chore(deps): update flow-mcp
```
