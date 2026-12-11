# Cloudflare cloudflared (bundled)

ZBCheck temporarily publishes **one** report through a Cloudflare Quick Tunnel.
It does **not** download, update or run a remote binary at runtime.

## Distribution

- The packaged executable **bundles** the verified `cloudflared.exe` inside
  `dist\ZBCheck.exe`; end users do not need an external copy.
- Source runs use `core/cloudflare/cloudflared.exe` in this directory.
- The Apache License 2.0 text is stored at `core/cloudflare/LICENSE`.

## Verified binary

During development the following was verified:

- `cloudflared 2026.12.0`
- SHA-256 `D0E5EA55D46D0D28E5B55029F5A960B08751594634EB75E43652AEEB0082BCBA`
- Valid Authenticode signature from Cloudflare, Inc.

If you update the binary, re-verify the release and hash yourself before
rebuilding.

## Behaviour

- The tunnel command is fixed: `tunnel --url http://127.0.0.1:<port>
  --no-autoupdate`.
- A link is shown only after a real `https://*.trycloudflare.com` URL appears and
  the process is still running.
- The publication stops after at most 30 minutes, on manual stop, or on exit.
- Quick Tunnel hostnames are temporary and change on every publication.
- The main Flask server is never exposed.

Do not commit `cloudflared.exe` to source control (it is git-ignored).
