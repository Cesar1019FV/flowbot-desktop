# Conectar FlowBot con Google Flow (flow-mcp)

FlowBot no maneja Flow directamente. Usa **flow-mcp**, un servidor local en
Node que abre un Chrome dedicado con tu sesión de Google y expone una API HTTP
en `127.0.0.1`. FlowBot le envía los prompts y recibe las imágenes.

```
FlowBot (Python) ──HTTP──> flow-mcp (Node) ──CDP──> Chrome ──> flow.google.com
```

## Qué es el CDP / DevTools

Chrome se puede controlar por el **Chrome DevTools Protocol (CDP)**: el mismo
canal que usan las DevTools cuando pulsas F12, pero por un puerto local
(`127.0.0.1:9333`). `flow-mcp` arranca Chrome con
`--remote-debugging-port=9333` y se conecta a ese puerto.

No hay que abrir DevTools a mano ni instalar nada en Chrome. El puerto escucha
solo en tu equipo. Si otro programa lo usa, cambia `FLOW_MCP_CDP_PORT`.

## Requisitos

- Windows 10/11 (o macOS).
- **Node.js 22 o superior**: `node --version`.
- Google Chrome instalado (no Chromium).
- Python 3.10+ y el `.venv` de FlowBot (`start.bat` lo prepara).
- Una cuenta de Google con acceso a Flow.
- La pantalla encendida durante la generación: Chrome se maneja de verdad.

## 1. Instalación (una vez)

En este equipo ya está instalado en:

```
C:\Users\César Andrés\Desktop\videos_largos_automatizacion\flow-mcp
```

Si hay que reinstalarlo:

```powershell
cd "C:\Users\César Andrés\Desktop\videos_largos_automatizacion"
git clone https://github.com/GTAI-1/flow-mcp.git
cd flow-mcp
npm install
npm run build
```

> El README de flow-mcp recomienda no instalarlo en una carpeta que OneDrive
> sincronice (Desktop, Documents, Downloads), porque puede dejar archivos
> "online-only" y romper `npm`/`node`. Aquí está en Desktop; si aparecen fallos
> raros, muévelo a `C:\Users\César Andrés\flow-mcp` y actualiza
> `FLOW_MCP_DIR` en `.env`.

## 2. Iniciar sesión en Flow (una vez)

```powershell
cd "C:\Users\César Andrés\Desktop\videos_largos_automatizacion\flow-mcp"
npm run login
```

Se abre Chrome con:

- perfil: `C:\Users\César Andrés\.flow-mcp\chrome-profile`
- CDP: `127.0.0.1:9333`
- Flow en inglés: `https://flow.google.com/?hl=en`

En esa ventana:

1. Inicia sesión con Google. Es Chrome normal: Google **no** lo bloquea.
2. Crea o abre un proyecto de Flow.
3. **Deja la ventana abierta.**

El comando termina, pero Chrome sigue. El perfil recuerda la sesión para las
siguientes ejecuciones.

El login lo hace siempre el proyecto. FlowBot no abre Chrome por su cuenta ni
usa cookies: solo llama a la API de flow-mcp.

## 3. Configurar FlowBot

Copia `.env.example` a `.env` y ajusta:

```
FLOW_MCP_DIR=C:\Users\César Andrés\Desktop\videos_largos_automatizacion\flow-mcp
FLOW_MCP_PORT=8787
```

Opcionales:

```
FLOW_MCP_OUTPUT=C:\Users\César Andrés\flow-mcp-out
FLOW_MCP_IMAGE_MODEL=Nano Banana Pro
FLOW_MCP_TIMEOUT_S=900
FLOW_MCP_WAIT_S=60
```

No guardes aquí contraseñas de Google: la sesión vive en el perfil de Chrome,
no en `.env`.

## 4. Comprobar

Con Chrome abierto en Flow, el panel del proyecto muestra la sesión y los
créditos:

```powershell
cd "C:\Users\César Andrés\Desktop\videos_largos_automatizacion\flow-mcp"
npm run studio
```

Abre `http://127.0.0.1:8787`.

Debe mostrar:

```
Sesión:   sí
Proyecto: sí
```

También puedes comprobar la API sin abrir la app:

```powershell
Invoke-WebRequest http://127.0.0.1:8787/api/health -UseBasicParsing
```

Debe devolver `{"name":"flow-mcp"}`.

## 5. Prueba de 5 imágenes separadas

Antes de generar un proyecto entero:

```powershell
.venv\Scripts\python tools\flow_test.py
```

o doble clic en `tools\flow_test.bat` (deja la ventana abierta al terminar).

Hace esto:

1. Arranca el servicio de flow-mcp si no está vivo.
2. Comprueba la sesión; si no hay, te dice cómo entrar.
3. Crea un **proyecto de Flow nuevo** para esta ejecución
   (`FlowBotPrueba 2026-12-08 19.05.12`). Lo que quedó a medias en la ejecución
   anterior vive en otro proyecto y no puede colarse como imagen nueva.
4. Envía **una sola petición** `POST /api/agent` con **5 escenas**. El agente
   de Flow recibe el guion entero, escribe y pulsa Start una vez. Cada escena
   pide el mismo tema con **un detalle distinto** y avisa de que no haga
   preguntas: genera directamente.
5. Las guarda en:

```
prueba_flow\images\s001.png
prueba_flow\images\s002.png
prueba_flow\images\s003.png
prueba_flow\images\s004.png
prueba_flow\images\s005.png
```

Salida esperada:

```
Proyecto de Flow: FlowBotPrueba 2026-12-08 19.05.12
Creando el proyecto de Flow «FlowBotPrueba 2026-12-08 19.05.12»…
Flow abierto en https://flow.google.com/project/...
Guardada: ...\prueba_flow\images\s001.png (123456 bytes)
...
```

Opciones:

| Flag | Qué hace |
|---|---|
| *(ninguno)* | Proyecto de Flow nuevo por ejecución (recomendado). |
| `--reuse` | Usa el proyecto que ya está abierto; ahorra proyectos, pero una generación huérfana puede aparecer como imagen nueva. |
| `--clean` | Borra `prueba_flow\images\*` y `flow-mcp-out\FlowBotPrueba*` antes de empezar. |

Edita `SUBJECT` y `DETAILS` en `tools/flow_test.py` para probar otro tema.

El agente de Flow hace las 5 en paralelo y flow-mcp numera cada archivo
(`scene-01` … `scene-05`) para que cada uno vuelva a su slot.

No gasta créditos: las imágenes cuestan 0 y se envía `max_credits: 0`.

## 6. La cola, las generaciones huérfanas y qué se puede borrar

La "cola" no es un archivo. Hay tres capas y solo una se borra desde el disco:

| Capa | Dónde vive | Cómo se elimina |
|---|---|---|
| Cola de flow-mcp | `flow-mcp/src/queue.ts`: un `Map` en memoria | Cerrando el proceso `node dist/index.js`. No queda nada en disco. |
| Generación en Flow | Servidores de Google, desde el clic en *Start generation* | Solo con *Stop* o *Move to trash* en la pestaña de Flow. Cerrar Chrome **no** la cancela. |
| Proyecto de Flow | `https://flow.google.com/project/<id>` | En Flow: seleccionar las tiles y *Move to trash*. |

Por eso una tanda interrumpida reaparece: Flow sigue generando la imagen que ya
había aceptado. Al relanzar, esa tile termina, obtiene un id nuevo y flow-mcp la
descarga como si fuera la imagen recién pedida. La API tampoco puede pararla:
`cancel` solo afecta a los trabajos `queued`; si el trabajo ya está `running`,
FlowBot ahora lo dice con un error en vez de callarse.

Desde esta versión FlowBot pide **un proyecto de Flow nuevo por tanda**
(`FLOW_MCP_FRESH_PROJECT=1`, valor por defecto). Con
`FLOW_MCP_FRESH_PROJECT=0` vuelve a reutilizar el proyecto abierto.

### 6.1 Modo agente: el toggle queda encendido

FlowBot ya no usa el composer clásico. Manda el guion al agente de Flow
(`POST /api/agent`), que escribe y pulsa *Start generation* una sola vez. Con
el agente encendido, Flow esconde el composer clásico: por eso el camino de
"una imagen por escena" apagaba el toggle y abría *Settings* para fijar modelo,
aspecto y x1 en cada imagen. Ese camino ya no se usa para imágenes.

El cambio vive en un **parche local de flow-mcp** (`flow-mcp/src/flow.ts`),
guardado como `docs/flow-mcp-agent-mode.patch`. Variables (entorno de flow-mcp,
no de FlowBot):

| Variable | Por defecto | Efecto |
|---|---|---|
| `FLOW_MCP_AGENT_ONLY` | encendido | `0` permite volver a una imagen por escena (y apaga el agente). |
| `FLOW_MCP_KEEP_AGENT_ON` | encendido | `0` restaura el comportamiento antiguo: apaga el agente al terminar la tanda. |
| `FLOW_MCP_AGENT_SETTINGS` | `confirm` | `none` no abre los ajustes del agente; `confirm` solo quita la pregunta antes de generar; `full` también fija aspecto, x1 y el modelo más nuevo. |

El aspecto, el modelo y x1 son los que tenga el proyecto: FlowBot no los toca.
Si quieres 9:16, cámbialo tú en el proyecto (o pon `FLOW_MCP_AGENT_SETTINGS=full`).

**Referencias y paleta:** el personaje fijo es opcional (`use_character` en
`project.json`). Si está activo se adjunta como `host`; las entre 5 y 10 imágenes
de referencia (rango configurable con `FLOWBOT_MIN_REFERENCE_IMAGES` y
`FLOWBOT_MAX_REFERENCE_IMAGES`) se adjuntan como `ref-1…N` para anclar estilo, paleta, iluminación y
escenografía (lugares, objetos y elementos recurrentes). La subida va en una
sola petición a `POST /api/upload_assets` (un único selector de archivos con
`multiple`); si Flow o el selector no admiten el lote, flow-mcp reintenta solo
las imágenes que falten una a una. Sin personaje no se envía `host` y cada
escena decide qué referencias usar. El agente recibe la regla de mantener una
paleta de colores similar en todas las imágenes.

**Nombres y descarga:** el prompt principal pide que cada imagen se llame
`scene-NN` con su número global de escena. Cuando el agente termina de generar,
flow-mcp le envía en la misma sesión un segundo prompt en inglés para renombrar
las últimas imágenes generadas a `scene-NN` en orden de escena, espera a que
termine y verifica los nombres en la rejilla antes de descargar. Después hace
una sola descarga por tanda: abre el menú ⋮ del proyecto (*More options*),
pulsa **Download project**, confirma el diálogo y descomprime el ZIP; cada
archivo se guarda como `scene-NN` usando el id del medio (y el nombre
renombrado como respaldo). No se adivina por el título resumen ni por el orden
de la rejilla; si los nombres no se pueden verificar, la tanda falla sin
mezclar escenas. Si el menú no aparece, cae en el método anterior (colección +
ZIP). El ZIP del proyecto solo trae esta tanda porque cada ejecución estrena
proyecto.

**Cuota del modelo:** si el agente contesta que al modelo no le quedan imágenes
del día (`Nano Banana 3 ... only has N images left in its 24-hour quota`) y
ofrece cambiar de modelo, flow-mcp pulsa sola la opción *Switch to … for all N
images* y sigue esperando, en vez de fallar la tanda.

`flow-mcp/` está fuera de git, así que una actualización puede pisar el parche.
Para volver a aplicarlo:

```powershell
git -C flow-mcp apply ..\docs\flow-mcp-agent-mode.patch
cd flow-mcp
npm run build
```

Limpieza segura (nada de esto rompe FlowBot):

```
%USERPROFILE%\flow-mcp-out\FlowBotPrueba*\    descargas de flow-mcp de la prueba
prueba_flow\images\*.png                      copias de la prueba
```

No borres nunca:

- `%USERPROFILE%\.flow-mcp\chrome-profile` → perderías la sesión de Google.
- `%USERPROFILE%\.flow-mcp\token` → la API dejaría de aceptar a FlowBot.
- `flow-mcp\` → es la dependencia Node.

## 7. Generar desde FlowBot

1. `start.bat`.
2. Pestaña **Audio**: elige el audio y los valores por tramo.
3. Pestaña **Guion**: genera el plan y los prompts (en inglés).
4. Pestaña **Imágenes**: **Generar imágenes en Flow**.
5. FlowBot arranca el servicio si hace falta, crea un **proyecto de Flow nuevo
   para esta tanda** y manda el guion al **agente** de Flow, que genera las
   imágenes en paralelo y las deja numeradas `scene-NN`.
6. Se guardan como `images/sXXX.png`; las que ya existen no se repiten.

El agente trabaja con las imágenes de Flow (`0` créditos) y flow-mcp reintenta
las escenas que se queden sin dibujar. El toggle del agente se queda encendido y
no se tocan modelo, aspecto ni x1.

Cada tanda estrena proyecto de Flow para que una generación huérfana de una
tanda interrumpida no se descargue como imagen nueva. Si prefieres reutilizar el
proyecto abierto, pon `FLOW_MCP_FRESH_PROJECT=0` en `.env`.

## 8. Problemas comunes

| Síntoma | Solución |
|---|---|
| `node: command not found` | Instala Node 22+ y reinicia la terminal. |
| `No encuentro flow-mcp en ...` | Corrige `FLOW_MCP_DIR` en `.env` o ejecuta `npm run build`. |
| `El servicio de Flow (flow-mcp) no respondió` | Ejecuta `cd flow-mcp` y `npm run login`; deja Chrome abierto. |
| `No hay sesión en Google Flow` | Inicia sesión en la ventana de flow-mcp (`npm run login`). |
| `inProject: false` / no hay proyecto | FlowBot crea uno; si falla, abre un proyecto en Chrome. |
| El puerto 8787 está ocupado | Cambia `FLOW_MCP_PORT` en `.env` y en el entorno de flow-mcp. |
| El puerto 9333 está ocupado | Cambia `FLOW_MCP_CDP_PORT` en el entorno de flow-mcp. |
| Flow sale en español | flow-mcp fuerza `?hl=en`; si falla, cambia el idioma de la cuenta o añade `?hl=en` a la URL. |
| "No puedes acceder" al iniciar sesión | Estás entrando en un navegador de Playwright. Usa `npm run login` (Chrome normal). |
| `npm install` falla en Windows | Comprueba Node 22+, permisos y que la carpeta no esté en OneDrive. |
| La generación tarda mucho | Normal: el agente las hace en paralelo; la descarga es un solo ZIP por tanda. |
| El agente dice que no quedan imágenes del modelo | Cuota diaria del modelo (Nano Banana 3 son ~5/día). flow-mcp pulsa solo *Switch to … for all N*; si no hay otra opción, espera el reset de 24 h o cambia el modelo en *Agent settings → Image defaults*. |
| Se cortó a mitad | Vuelve a pulsar Generar: solo faltan las que no se descargaron. La tanda nueva estrena proyecto de Flow, así que lo que Flow siguió generando se queda atrás. || Reaparece una imagen del prompt anterior | Es una generación huérfana: ciérrala con *Stop*/*Move to trash* en Flow. Con `FLOW_MCP_FRESH_PROJECT=1` (por defecto) no puede volver a colarse. |
| Flow cambió y flow-mcp falla | Actualiza flow-mcp (`git pull`, `npm install`, `npm run build`). |

## 9. Seguridad

- `C:\Users\César Andrés\.flow-mcp\chrome-profile` contiene tu sesión de
  Google: trátalo como una contraseña y no lo compartas.
- `C:\Users\César Andrés\.flow-mcp\token` autoriza la API local; no lo
  publiques.
- La API escucha solo en `127.0.0.1`.
- No abras el perfil de flow-mcp con Playwright ni con
  `launch_persistent_context`: Google puede revocar la sesión.
- `cookies.txt` ya no se usa. Bórralo si lo tienes.

## 10. Actualizar flow-mcp

```powershell
cd "C:\Users\César Andrés\Desktop\videos_largos_automatizacion\flow-mcp"
git pull
npm install
npm run build
```

Reinicia FlowBot. Si quieres poder volver atrás, apunta el commit:

```powershell
git rev-parse HEAD
```

## 11. Desinstalar

1. Cierra Chrome y FlowBot.
2. Borra la carpeta `flow-mcp`.
3. Borra `C:\Users\César Andrés\.flow-mcp` (perfil y token).
4. Borra `C:\Users\César Andrés\flow-mcp-out` (imágenes descargadas).
