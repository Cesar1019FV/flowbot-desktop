# flow-mcp incluido en este repositorio

`flow-mcp/` se versiona aquí como dependencia del proyecto para que un clon
tenga todo lo necesario. No se versionan `flow-mcp/node_modules/` ni
`flow-mcp/dist/`: `start.bat` los instala y compila si faltan.

## Procedencia

- Upstream: https://github.com/GTAI-1/flow-mcp.git
- Rama base: `main`
- Commit base: `1a3460b` — *Reconnect when the Flow Chrome has no tabs left*
- Parche local: `docs/flow-mcp-agent-mode.patch`

El código incluido en `flow-mcp/src/` lleva ya el parche aplicado. El `.git`
del clon se movió fuera del repositorio (backup en
`%USERPROFILE%\flow-mcp-git-backup`) para que no quede un repositorio anidado.

## Cómo actualizar flow-mcp

1. Clona el upstream en una carpeta aparte:

   ```powershell
   git clone https://github.com/GTAI-1/flow-mcp.git flow-mcp-upstream
   cd flow-mcp-upstream
   npm install
   ```

2. Aplica el parche local:

   ```powershell
   git apply ..\docs\flow-mcp-agent-mode.patch
   ```

3. Copia el código actualizado sobre este repositorio:

   ```powershell
   robocopy .\src ..\flow-mcp\src /MIR
   robocopy .\scripts ..\flow-mcp\scripts /MIR
   copy package.json ..\flow-mcp\package.json
   copy package-lock.json ..\flow-mcp\package-lock.json
   ```

4. Compila en `flow-mcp`:

   ```powershell
   cd ..\flow-mcp
   npm install
   npm run build
   ```

5. Revisa `docs/flow-mcp-agent-mode.patch` si el upstream cambió las zonas que
   toca el parche, y actualízalo con `git diff`.

## Uso normal

`start.bat` comprueba `flow-mcp/node_modules` y `flow-mcp/dist/index.js`. Si
faltan, ejecuta `npm install` y `npm run build` automáticamente. Solo hace
falta `npm run login` una vez para guardar la sesión de Google en
`%USERPROFILE%\.flow-mcp\chrome-profile`.
