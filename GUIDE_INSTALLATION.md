# FlowBot Installation Guide

FlowBot turns an audio file into a video of synchronized images.
It uses Whisper for transcription, AI for the prompts, and **flow-mcp** to
generate the images in Google Flow.

## 1. Requirements

| Software | Version | Purpose |
|---|---|---|
| Windows 10/11 | — | Operating system |
| Python | 3.10 or newer | FlowBot |
| Node.js | 22 or newer | flow-mcp |
| Google Chrome | recent | Flow |
| ffmpeg + ffprobe | recent | audio and video |
| Google account | with Flow access | image generation |

Do **not** install ffmpeg with `winget` or `choco`. Install it manually (step 5).

## 2. Install Python

1. Go to https://www.python.org/downloads/
2. Download Python 3.10 or newer for Windows.
3. In the installer, check **Add python.exe to PATH**.
4. Finish the installation and open a new terminal:

```powershell
python --version
py --version
```

## 3. Install Node.js

1. Go to https://nodejs.org/ and download the **LTS** version.
2. Install it with the default options and check **Add to PATH**.
3. Open a new terminal:

```powershell
node --version
npm --version
```

It must be Node 22 or newer.

## 4. Install Google Chrome

Download it from https://www.google.com/chrome/ and install it.
FlowBot uses the installed Chrome; it does not download Chromium.

## 5. Install ffmpeg manually (no commands)

1. Download an ffmpeg ZIP for Windows:
   - https://www.gyan.dev/ffmpeg/builds/ → `ffmpeg-release-essentials.zip`
   - or https://github.com/BtbN/FFmpeg-Builds/releases → `ffmpeg-master-latest-win64-gpl.zip`
2. Extract the ZIP into `C:\ffmpeg`.
   It must look like this:

```
C:\ffmpeg\bin\ffmpeg.exe
C:\ffmpeg\bin\ffprobe.exe
```

3. Add `C:\ffmpeg\bin` to PATH:
   - Press `Win + R`, type `sysdm.cpl`, press Enter.
   - Open the **Advanced** tab → **Environment Variables**.
   - Under **System variables**, select `Path` → **Edit**.
   - Click **New** → type `C:\ffmpeg\bin` → OK on every window.
4. Close and open a **new** terminal:

```powershell
ffmpeg -version
ffprobe -version
```

If Windows says the command is not recognized, check that the path you added
is `C:\ffmpeg\bin` (not `C:\ffmpeg`) and reopen the terminal or restart the PC.

## 6. Get FlowBot

Download or clone the project and place it in a folder, for example:

```
C:\Users\<user>\Desktop\videos_largos_automatizacion
```

Open a terminal in that folder (the project root).

## 7. Install Python dependencies

The easy way: double-click `start.bat`. The first time it creates `.venv` and
installs `requirements.txt`. On later runs you will see:

```
[1/5] Python found: Python 3.12.x
[4/5] Python environment found.
[4/5] Python packages already installed.
```

Manual:

```powershell
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## 8. Install flow-mcp

The `flow-mcp` folder is included in this repository, next to `src`. It is the
local Node dependency that drives Google Flow. You do not need to clone it.
`start.bat` installs and builds it automatically if `node_modules` or `dist`
are missing; to do it by hand:

```powershell
cd flow-mcp
npm install
npm run build
npm run login
```

FlowBot reads its path from `FLOW_MCP_DIR` in `.env`; by default it uses
`flow-mcp`.

`npm run login` opens Chrome with its own profile:

```
C:\Users\<user>\.flow-mcp\chrome-profile
```

In that window:

1. Sign in with Google.
2. Create or open a Flow project.
3. Leave the window open.

The profile remembers the session for later runs. FlowBot does not use exported
cookies or your personal Chrome profile.

> If possible, do not put `flow-mcp` inside a folder synced by OneDrive.
> If `npm` fails with "online-only" files, move it outside the Desktop.

## 9. Configure `.env`

`start.bat` creates `.env` from `.env.example` if it is missing. Fill it in:

```
OPENAI_BASE_URL=https://ollama.com/v1
OPENAI_API_KEY=your-key
OPENAI_MODEL=gemma4:31b

# Optional: flow-mcp is included in this repo, so leave this commented.
# FLOW_MCP_DIR=C:\path\to\flow-mcp
FLOW_MCP_PORT=8787
```

`FLOW_MCP_DIR` is optional: by default FlowBot uses the included `flow-mcp`
folder. Only set it if you keep flow-mcp somewhere else.

Optional:

```
FLOW_MCP_OUTPUT=C:\Users\<user>\flow-mcp-out
FLOW_MCP_IMAGE_MODEL=Nano Banana Pro
FLOW_MCP_TIMEOUT_S=900
FLOW_MCP_WAIT_S=60
```

Save `.env` as UTF-8. Do not put Google passwords in it: the session lives in
the flow-mcp Chrome profile.

## 10. Verify the installation

```powershell
.venv\Scripts\python.exe src\app.py --check
```

Everything should be `[OK]`: Python, flow-mcp, Whisper, OpenAI, ffmpeg,
ffprobe, Chrome, Flow profile, and AI.

## 11. Five separate images

With Chrome open in Flow and the session active:

```powershell
.venv\Scripts\python.exe tools\flow_test.py
```

It sends **one HTTP request** `POST /api/agent` with **five scenes**. Flow's
agent receives the whole script, types it and presses Start once, so the Agent
toggle stays on and no model, aspect or x1 setting is touched. Each scene asks
for the same subject with **its own detail** and says not to ask questions: just
generate. It saves five files:

```
prueba_flow\images\s001.png
prueba_flow\images\s002.png
prueba_flow\images\s003.png
prueba_flow\images\s004.png
prueba_flow\images\s005.png
```

Flow's agent draws the five in parallel and flow-mcp numbers each file
(`scene-01` … `scene-05`) so every one goes back to its own slot. Change
`SUBJECT` and `DETAILS` in `tools/flow_test.py` to test another subject. It does
not spend credits: images cost 0.

FlowBot never uses the plain composer for images: that path has to switch the
Agent toggle off and set model, aspect and x1 for every image. The behaviour
lives in a local patch to flow-mcp (`flow-mcp/src/flow.ts`), kept as
`docs/flow-mcp-agent-mode.patch`; reapply it and run `npm run build` after
updating flow-mcp. Switches (environment of flow-mcp):

| Variable | Default | Effect |
|---|---|---|
| `FLOW_MCP_AGENT_ONLY` | on | `0` allows one image per scene again (and switches the agent off). |
| `FLOW_MCP_KEEP_AGENT_ON` | on | `0` restores the old tail that switched the agent off. |
| `FLOW_MCP_AGENT_SETTINGS` | `confirm` | `none` never opens the agent settings; `full` also sets aspect, x1 and the newest model. |

Each run creates its **own Flow project** (`FlowBotPrueba <timestamp>`). If a
previous run was interrupted, Flow may still be rendering the image it already
accepted; keeping it in the old project stops flow-mcp from downloading it as
if it were a new one. Flags:

| Flag | Effect |
|---|---|
| *(none)* | New Flow project per run (recommended). |
| `--reuse` | Use the project already open. |
| `--clean` | Delete `prueba_flow\images\*` and `flow-mcp-out\FlowBotPrueba*` first. |

The job queue itself lives only in flow-mcp's memory (`flow-mcp/src/queue.ts`);
closing its Node process clears it and leaves nothing on disk. A generation
already started in Flow is Google-side: only Flow's *Stop* or *Move to trash*
cancels it. Never delete `~/.flow-mcp/chrome-profile` (you would lose the Google
session) or `~/.flow-mcp/token`.

## 12. Run FlowBot

```powershell
start.bat
```

1. **Audio** tab: choose the audio and the per-segment durations.
2. **Script** tab: generate the plan and the prompts.
3. **Images** tab: click **Generate images in Flow**.
4. **Video** tab: rendering is explicit; it never runs by itself.

Images are saved as `images\sXXX.png` and are not regenerated if they already
exist.

## 13. What `start.bat` does

- Checks **Python**, **Node.js + npm**, and **ffmpeg + ffprobe** before doing
  anything. If one is missing, it shows where to download it and stops.
- Creates `.venv` if it is missing.
- Checks the Python packages. If they are already installed it prints
  `Python packages already installed.`; otherwise it installs them.
- Reads `FLOW_MCP_DIR` from `.env` (or uses `flow-mcp` by default).
- Checks `flow-mcp\node_modules`. If they are already installed it prints
  `flow-mcp packages already installed.`; otherwise it runs `npm install`.
- Checks `flow-mcp\dist\index.js`. If it is missing, it runs `npm run build`.
- Warns if flow-mcp does not have a Google session yet.
- Opens the app.

The first run, when packages are missing, can take several minutes.

## 14. Troubleshooting

| Symptom | Solution |
|---|---|
| `python` is not recognized | Reinstall Python and check "Add to PATH". |
| `node` is not recognized | Reinstall Node.js LTS and check "Add to PATH". |
| `ffmpeg` is not recognized | Add `C:\ffmpeg\bin` to PATH and open a new terminal. |
| `The Flow service (flow-mcp) did not respond` | Check `FLOW_MCP_DIR`, run `npm run build`, and check port 8787. |
| `LOGIN_REQUIRED` | Run `cd flow-mcp` and `npm run login`; sign in and open a project. |
| Flow appears in another language | flow-mcp forces `?hl=en`; if it fails, change the account language. |
| Port 8787 is already in use | Change `FLOW_MCP_PORT` in `.env`. |
| `npm install` fails | Check Node 22+, permissions, and that the folder is not in OneDrive. |
| Generation is slow | Normal: flow-mcp waits 25–70 seconds between images. |
| It stopped halfway | Click Generate again; only the missing images will be created. |

## 15. Updating

FlowBot:

```powershell
# download the new project version
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

flow-mcp:

```powershell
cd flow-mcp
git pull
npm install
npm run build
```

Restart FlowBot. You do not need to sign in again if the profile is still valid.

## 16. Security

- `C:\Users\<user>\.flow-mcp\chrome-profile` contains your Google session:
  treat it like a password and never share it.
- `C:\Users\<user>\.flow-mcp\token` authorizes the local API; do not publish it.
- The API listens only on `127.0.0.1`.
- Do not open the flow-mcp profile with Playwright or inject cookies.
- Automating Flow may violate Google's terms of service; use a secondary
  account when possible.
