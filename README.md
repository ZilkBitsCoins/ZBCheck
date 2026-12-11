# ZBCheck 0.1.0

> **[English](#english)** · **[Español](#español)**

---

## English

ZBCheck is a **free, open-source, local Windows diagnostic application** with a
desktop-style web interface. It collects real system information in read-only
mode, explains the results in Spanish or English, generates standalone HTML/JSON
reports and can temporarily publish one report through a token-protected link.

It is designed for **technicians and end users** to run a quick, safe
self-diagnosis of a machine: no installation, no administrator rights and no
changes to the system.

> **Scope of version 0.1.0**
> ZBCheck is a **diagnostic-only** tool. It does **not** activate Windows or
> Office, does not modify the system, does not disable Defender or the Firewall,
> and does not include evasion code. There is no activation engine and no
> activation or system-changing feature is planned.

### Open source and free

ZBCheck is **open source**, released under the MIT licence. You are free to
use, study, modify and redistribute it — for personal or professional use — for
diagnostic and support purposes.

- **Free to use and distribute.** No fees, no registration, no telemetry.
- **For technicians** — collect detailed, explainable diagnostics and generate
  reports to share with a colleague or a client.
- **For end users** — get a clear, plain-language health check of Windows,
  Office, hardware and key services without touching anything.

### Features

- Local Flask application bound to `127.0.0.1` with an ephemeral port.
- User mode and technician mode, light/dark themes, Spanish and English.
- Real read-only PowerShell collection of Windows, Office, hardware, services
  and health indicators. Unavailable data is shown as unavailable, never faked.
- Self-contained, offline, printable `report.html` plus machine-readable
  `report.json` and `meta.json`.
- Temporary sharing of **one** report through an independent, in-memory HTTP
  server protected by a cryptographic token and published with a Cloudflare
  Quick Tunnel for at most 30 minutes.
- **PWA app window**: a web manifest, service worker and icons turn the local
  interface into an installable-looking standalone window. The packaged
  executable opens it directly instead of a browser tab.
- **Bundled cloudflared**: the packaged executable carries a verified
  `cloudflared` binary, so sharing needs no external file.
- No database, no Electron, no administrator rights at startup, no telemetry.
- Writable data stays in the project folder during development and in
  `%LOCALAPPDATA%\ZBCheck` in the packaged build.

### Requirements

- Windows 10/11 (primary target).
- Microsoft Edge or another Chromium-based browser for the standalone app
  window (Windows 10/11 include Edge). The app falls back to the default
  browser if none is found.
- Python 3.12 or newer for running from source.
- PowerShell 5.1 (included with Windows) for diagnostics.
- For sharing: an internet connection. `cloudflared` is bundled with the
  packaged build and stored in `core/cloudflare/` for source runs.

### Run from source

On Windows you can double-click `start.bat`, which creates `.venv`, installs the
dependencies and starts ZBCheck. Or run manually:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python run.py
```

Useful options:

```powershell
python run.py --no-browser
python run.py --browser
python run.py --port 8765
python run.py --debug
```

The launcher opens the standalone app window by default, writes `runtime.json`,
and stops the server when you select **Settings → Exit ZBCheck** (or press
`Ctrl+C`). Use `--browser` to open a normal browser tab instead.

### Tests

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

The test suite avoids PowerShell and never modifies the host: it uses temporary
data folders, fake diagnostic payloads and a local loopback report server.

### Verification performed

- `29` pytest tests cover the language catalogs, pages, host/CSRF checks, report
  escaping, atomic storage, token-protected report server, tunnel URL validation,
  missing-cloudflared handling, and the PWA manifest/service-worker routes.
- Runtime verification on Windows 10 22H2 with Python 3.13.14: launcher start and
  clean shutdown, real read-only PowerShell collection (12 checks), report
  generation/view/download, language/theme switching and the packaged executable.
- The packaged build was produced with `PyInstaller 6.22.3` and exercised
  end-to-end from `dist\ZBCheck.exe`.
- **Live Quick Tunnel verified** with `cloudflared 2026.12.0` (valid Cloudflare
  signature, SHA-256 checked): the publication became active with a real
  `https://*.trycloudflare.com` link, the report loaded through the public URL,
  an invalid token returned `404`, manual stop made the link unreachable, and
  the application shut down cleanly.
- The missing-binary error path remains covered by tests. Quick Tunnel hostnames
  can take a few seconds to resolve after the link is shown; this is normal
  Cloudflare behaviour.

### Build the executable

```powershell
.\build.bat
```

or manually:

```powershell
python -m pip install -r requirements-dev.txt
python -m PyInstaller ZBCheck.spec --noconfirm
```

The result is `dist\ZBCheck.exe`. It is a **windowed** build: no console window
appears, the standalone app window opens instead, and fatal startup errors are
shown in a message box. The executable **bundles** a verified `cloudflared`
binary, so sharing needs no external file.

### Temporary report sharing

1. Generate a report in user or technician mode.
2. Select **Share report** and review the summary.
3. Select **Start publishing**.

ZBCheck then:

- copies the already-generated HTML into memory;
- starts a second HTTP server bound to `127.0.0.1` on a random port;
- creates a random token, stores only its SHA-256 digest, and requires the token
  in the URL path;
- starts `cloudflared tunnel --url http://127.0.0.1:<port> --no-autoupdate`;
- shows a link only after cloudflared prints a real
  `https://*.trycloudflare.com` URL;
- stops the tunnel, the report server and the token after 30 minutes, on manual
  stop, on application exit, or if startup fails.

The main Flask server is never published. The report server has no directory
listing, upload endpoint, JSON API or command execution. Only the selected
report is served.

#### Bundled cloudflared

The packaged executable includes a verified `cloudflared` binary, so end users
do not need to supply one. When running from source, the app uses
`core/cloudflare/cloudflared.exe`.

The binary itself is **not committed** to this repository (it is git-ignored):
place a verified `cloudflared.exe` in `core/cloudflare/` to enable sharing when
running from source or building your own executable. A build without it still
works; only temporary sharing is disabled.

ZBCheck **never downloads or runs a remote binary at runtime**. The Settings
page reports whether cloudflared was found and its version; a missing binary is
shown as a clear error and no fake link is generated.

Cloudflare Quick Tunnels are intended for testing. The hostname is temporary and
changes on every publication.

### Privacy

Reports intentionally exclude:

- user name and computer name;
- IP and MAC addresses;
- serial numbers and unique device identifiers;
- full product keys (only licence names/status are read);
- full Event Viewer messages (only event IDs, providers and timestamps).

Diagnostics are read-only. Logs rotate locally and redact known secret patterns,
including report tokens and product-key-shaped strings. The application does not
send telemetry.

### Project structure

```text
ZBCheck/
├─ app/
│  ├─ __init__.py              Flask application factory
│  ├─ routes/                  Pages and JSON APIs
│  ├─ services/                PowerShell runner, normalisers, diagnostics
│  ├─ reports/                 Report data, HTML generator, storage, server,
│  │                           token manager, tunnel and publication manager
│  ├─ templates/               Jinja templates
│  └─ static/                  CSS, JavaScript, icons and brand assets
├─ config/
│  ├─ settings.json            Bundled defaults
│  └─ languages/{es,en}.json   Flat translation catalogs
├─ core/
│  ├─ powershell/              Read-only collector
│  ├─ cloudflare/              Bundled cloudflared binary + Apache 2.0 licence
│  └─ batch/                   Reserved launcher area
├─ launcher.py                 Local server, single instance, app window, shutdown
├─ run.py                      Source entry point
├─ start.bat                   Source launcher (creates .venv, installs, runs)
├─ ZBCheck.spec               PyInstaller one-file build
├─ build.bat                   Test + build script
└─ tests/                      Non-destructive pytest suite
```

### Architecture notes

- The Flask app factory wires paths, logging, translations, security, settings,
  diagnostics, report storage/generator and the publication manager.
- All state-changing requests require a CSRF token and an optional `Origin`
  check. Requests with non-loopback `Host` headers are rejected.
- Frontend code uses only same-origin scripts/styles (strict CSP) and DOM APIs;
  no inline scripts or external CDNs. The CSP also allows the same-origin
  service worker and web manifest.
- A service worker caches the app shell and provides an offline fallback, while
  API calls and reports always use the network.
- The report HTML is rendered with Jinja autoescaping and a strict undefined
  policy, then served with a restrictive CSP.
- Report publication is isolated from the main application server.

### Out of scope

ZBCheck is a diagnostic tool and does not include:

- activation of Windows or Office, or any other system-changing action
  (activation, service changes, policy changes);
- integration of the Microsoft Activation Scripts engine;
- disabling of Defender, the Firewall, AMSI or other protections;
- automatic download or update of `cloudflared` or any other binary;
- persistent multi-report sharing. Only one immutable report is published at a
  time.

### Licence

Original ZBCheck code is released under the **MIT licence** — free to use,
modify and redistribute. Third-party components retain their own licences; see
`NOTICE`. The bundled `cloudflared` binary is licensed under the Apache License
2.0 (see `core/cloudflare/LICENSE`).

---

## Español

ZBCheck es una **aplicación de diagnóstico de Windows local, gratuita y de
código abierto**, con una interfaz web de estilo escritorio. Recopila
información real del sistema en modo de solo lectura, explica los resultados en
español o inglés, genera informes HTML/JSON independientes y puede publicar
temporalmente un informe mediante un enlace protegido por token.

Está pensada para que **técnicos y usuarios finales** hagan un autodiagnóstico
rápido y seguro del equipo: sin instalación, sin permisos de administrador y sin
cambios en el sistema.

> **Alcance de la versión 0.1.0**
> ZBCheck es una herramienta **solo de diagnóstico**. **No** activa Windows ni
> Office, no modifica el sistema, no desactiva Defender ni el Firewall y no
> incluye código de evasión. No hay motor de activación ni está prevista ninguna
> función de activación o de cambio del sistema.

### Código abierto y uso libre

ZBCheck es **código abierto**, publicado bajo la licencia MIT. Eres libre de
usarlo, estudiarlo, modificarlo y redistribuirlo —para uso personal o
profesional— con fines de diagnóstico y soporte.

- **Uso y distribución libres.** Sin costes, sin registro, sin telemetría.
- **Para técnicos** — recopila diagnósticos detallados y explicables y genera
  informes para compartir con un compañero o un cliente.
- **Para usuarios finales** — obtén una revisión clara y en lenguaje sencillo de
  Windows, Office, el hardware y los servicios clave sin tocar nada.

### Funcionalidades

- Aplicación Flask local vinculada a `127.0.0.1` con un puerto efímero.
- Modo usuario y modo técnico, temas claro/oscuro, español e inglés.
- Recopilación real de solo lectura vía PowerShell de Windows, Office, hardware,
  servicios e indicadores de salud. Los datos no disponibles se muestran como no
  disponibles; nunca se inventan.
- `report.html` autónomo, sin conexión e imprimible, además de `report.json` y
  `meta.json` legibles por máquina.
- Publicación temporal de **un** informe a través de un servidor HTTP
  independiente en memoria, protegido por token criptográfico y publicado con un
  Cloudflare Quick Tunnel durante un máximo de 30 minutos.
- **Ventana de aplicación PWA**: un manifiesto web, un service worker e iconos
  convierten la interfaz local en una ventana independiente con aspecto de
  instalable. El ejecutable empaquetado la abre directamente en lugar de una
  pestaña del navegador.
- **cloudflared integrado**: el ejecutable empaquetado incluye un binario
  `cloudflared` verificado, por lo que compartir no requiere ningún archivo
  externo.
- Sin base de datos, sin Electron, sin permisos de administrador al iniciar, sin
  telemetría.
- Los datos de escritura se guardan en la carpeta del proyecto durante el
  desarrollo y en `%LOCALAPPDATA%\ZBCheck` en la versión empaquetada.

### Requisitos

- Windows 10/11 (objetivo principal).
- Microsoft Edge u otro navegador basado en Chromium para la ventana de
  aplicación independiente (Windows 10/11 incluyen Edge). La aplicación usa el
  navegador predeterminado como respaldo si no encuentra ninguno.
- Python 3.12 o superior para ejecutar desde el código fuente.
- PowerShell 5.1 (incluido con Windows) para los diagnósticos.
- Para compartir: conexión a internet. `cloudflared` va integrado en la versión
  empaquetada y se guarda en `core/cloudflare/` para ejecutar desde el código.

### Ejecutar desde el código fuente

En Windows puedes hacer doble clic en `start.bat`, que crea `.venv`, instala las
dependencias e inicia ZBCheck. O ejecútalo manualmente:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python run.py
```

Opciones útiles:

```powershell
python run.py --no-browser
python run.py --browser
python run.py --port 8765
python run.py --debug
```

El lanzador abre la ventana de aplicación independiente por defecto, escribe
`runtime.json` y detiene el servidor cuando eliges **Configuración → Salir de
ZBCheck** (o pulsas `Ctrl+C`). Usa `--browser` para abrir una pestaña normal del
navegador en su lugar.

### Pruebas

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

La suite de pruebas evita PowerShell y nunca modifica el equipo: usa carpetas de
datos temporales, datos de diagnóstico falsos y un servidor de informes local en
loopback.

### Verificación realizada

- `29` pruebas de pytest cubren los catálogos de idiomas, las páginas, las
  comprobaciones de host/CSRF, el escapado de informes, el almacenamiento
  atómico, el servidor de informes protegido por token, la validación de URL de
  túnel, el manejo de cloudflared ausente y las rutas del manifiesto/service
  worker de la PWA.
- Verificación en tiempo de ejecución en Windows 10 22H2 con Python 3.13.14:
  inicio y apagado limpio del lanzador, recopilación real de solo lectura con
  PowerShell (12 comprobaciones), generación/visualización/descarga de informes,
  cambio de idioma/tema y el ejecutable empaquetado.
- La versión empaquetada se generó con `PyInstaller 6.22.3` y se probó de
  extremo a extremo desde `dist\ZBCheck.exe`.
- **Quick Tunnel real verificado** con `cloudflared 2026.12.0` (firma de
  Cloudflare válida, SHA-256 comprobado): la publicación se activó con un enlace
  real `https://*.trycloudflare.com`, el informe cargó por la URL pública, un
  token inválido devolvió `404`, la detención manual dejó el enlace inaccesible
  y la aplicación se cerró limpiamente.
- La ruta de error por binario ausente sigue cubierta por pruebas. Los nombres
  de host de Quick Tunnel pueden tardar unos segundos en resolverse después de
  mostrar el enlace; es el comportamiento normal de Cloudflare.

### Compilar el ejecutable

```powershell
.\build.bat
```

o manualmente:

```powershell
python -m pip install -r requirements-dev.txt
python -m PyInstaller ZBCheck.spec --noconfirm
```

El resultado es `dist\ZBCheck.exe`. Es una compilación **sin ventana de
consola**: no aparece ninguna consola, se abre la ventana de aplicación
independiente y los errores graves de inicio se muestran en un cuadro de
diálogo. El ejecutable **incluye** un binario `cloudflared` verificado, por lo
que compartir no requiere ningún archivo externo.

### Publicación temporal de informes

1. Genera un informe en modo usuario o técnico.
2. Selecciona **Compartir informe** y revisa el resumen.
3. Selecciona **Iniciar publicación**.

ZBCheck entonces:

- copia el HTML ya generado en memoria;
- inicia un segundo servidor HTTP vinculado a `127.0.0.1` en un puerto aleatorio;
- crea un token aleatorio, guarda solo su hash SHA-256 y exige el token en la
  ruta de la URL;
- inicia `cloudflared tunnel --url http://127.0.0.1:<puerto> --no-autoupdate`;
- muestra un enlace solo después de que cloudflared imprima una URL real
  `https://*.trycloudflare.com`;
- detiene el túnel, el servidor de informes y el token a los 30 minutos, al
  detener manualmente, al salir de la aplicación o si el inicio falla.

El servidor Flask principal nunca se publica. El servidor de informes no tiene
listado de directorios, ni endpoint de subida, ni API JSON ni ejecución de
comandos. Solo se sirve el informe seleccionado.

#### cloudflared integrado

El ejecutable empaquetado incluye un binario `cloudflared` verificado, por lo
que los usuarios finales no necesitan aportar uno. Al ejecutar desde el código
fuente, la aplicación usa `core/cloudflare/cloudflared.exe`.

El binario en sí **no se incluye** en este repositorio (está en `.gitignore`):
coloca un `cloudflared.exe` verificado en `core/cloudflare/` para habilitar el
compartir al ejecutar desde el código o al compilar tu propio ejecutable. Una
compilación sin él sigue funcionando; solo se desactiva la publicación temporal.

ZBCheck **nunca descarga ni ejecuta un binario remoto en tiempo de ejecución**.
La página de Configuración informa de si se encontró cloudflared y su versión;
un binario ausente se muestra como un error claro y no se genera ningún enlace
falso.

Los Quick Tunnels de Cloudflare están pensados para pruebas. El nombre de host
es temporal y cambia en cada publicación.

### Capturas de reporte remoto en dispositivo moviles.

<img width="350" height="720" alt="image" src="https://github.com/user-attachments/assets/347f00af-d7a4-4008-b493-6e500dcbd746" />

<img width="350" height="720" alt="image" src="https://github.com/user-attachments/assets/cf20ff6e-9847-4265-a04e-85f3ceb92d0d" />



### Capturas de programa funcionando en Windows 10.

<img width="1080" height="720" alt="image" src="https://github.com/user-attachments/assets/67f351bf-79ef-4162-921a-f7402c199c14" />



### Captura de reporte generado.
<img width="1080" height="720" alt="image" src="https://github.com/user-attachments/assets/4fb078a9-de08-4643-98d5-86b367d8d088" />



### Captura de proceso de compartir.
<img width="1080" height="720" alt="image" src="https://github.com/user-attachments/assets/538b377e-e076-4bff-aa08-bbeb0c811002" />



### Captura de link generado para compartir (El enlace se genera con un máximo de uso de 30 minutos)
<img width="1080" height="720" alt="image" src="https://github.com/user-attachments/assets/719edc7e-d56e-4484-a52a-5e2624099b5f" />



### Privacidad

Los informes excluyen intencionadamente:

- nombre de usuario y nombre del equipo;
- direcciones IP y MAC;
- números de serie e identificadores únicos del dispositivo;
- claves de producto completas (solo se leen nombres/estado de licencia);
- mensajes completos del Visor de eventos (solo IDs de evento, proveedores y
  marcas de tiempo).

Los diagnósticos son de solo lectura. Los registros rotan localmente y redactan
patrones de secretos conocidos, incluidos los tokens de informe y las cadenas
con forma de clave de producto. La aplicación no envía telemetría.

### Estructura del proyecto

```text
ZBCheck/
├─ app/
│  ├─ __init__.py              Fábrica de la aplicación Flask
│  ├─ routes/                  Páginas y APIs JSON
│  ├─ services/                Ejecutor de PowerShell, normalizadores, diagnósticos
│  ├─ reports/                 Datos de informe, generador HTML, almacenamiento, servidor,
│  │                           gestor de tokens, túnel y gestor de publicación
│  ├─ templates/               Plantillas Jinja
│  └─ static/                  CSS, JavaScript, iconos y recursos de marca
├─ config/
│  ├─ settings.json            Valores por defecto empaquetados
│  └─ languages/{es,en}.json   Catálogos de traducción planos
├─ core/
│  ├─ powershell/              Recolector de solo lectura
│  ├─ cloudflare/              Binario cloudflared integrado + licencia Apache 2.0
│  └─ batch/                   Área de lanzador reservada
├─ launcher.py                 Servidor local, instancia única, ventana de aplicación, apagado
├─ run.py                      Punto de entrada desde el código
├─ start.bat                   Lanzador desde código (crea .venv, instala, ejecuta)
├─ ZBCheck.spec               Compilación one-file de PyInstaller
├─ build.bat                   Script de pruebas + compilación
└─ tests/                      Suite de pytest no destructiva
```

### Notas de arquitectura

- La fábrica de la aplicación Flask conecta rutas, registro, traducciones,
  seguridad, configuración, diagnósticos, almacenamiento/generador de informes y
  el gestor de publicación.
- Todas las peticiones que cambian estado requieren un token CSRF y una
  comprobación opcional de `Origin`. Se rechazan las peticiones con cabeceras
  `Host` que no sean loopback.
- El código del frontend solo usa scripts/estilos del mismo origen (CSP
  estricta) y APIs del DOM; sin scripts inline ni CDNs externos. La CSP también
  permite el service worker y el manifiesto web del mismo origen.
- Un service worker cachea la "shell" de la aplicación y ofrece un respaldo sin
  conexión, mientras que las llamadas a la API y los informes siempre usan la
  red.
- El HTML del informe se renderiza con autoescapado de Jinja y una política
  estricta de variables indefinidas, y se sirve con una CSP restrictiva.
- La publicación de informes está aislada del servidor principal de la
  aplicación.

### Fuera de alcance

ZBCheck es una herramienta de diagnóstico y no incluye:

- activación de Windows u Office, ni ninguna otra acción que cambie el sistema
  (activación, cambios de servicios, cambios de políticas);
- integración del motor de Microsoft Activation Scripts;
- desactivación de Defender, el Firewall, AMSI u otras protecciones;
- descarga o actualización automática de `cloudflared` o de cualquier otro
  binario;
- publicación persistente de varios informes. Solo se publica un informe
  inmutable a la vez.

### Licencia

El código original de ZBCheck se publica bajo la **licencia MIT** — libre de
usar, modificar y redistribuir. Los componentes de terceros conservan sus
propias licencias; consulta `NOTICE`. El binario `cloudflared` integrado está
bajo la licencia Apache 2.0 (ver `core/cloudflare/LICENSE`).
