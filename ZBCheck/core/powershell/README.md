# PowerShell diagnostics

`collect_diagnostics.ps1` is the read-only system collector used by ZBCheck.

- It never changes activation, services, firewall, Defender or update settings.
- It does not require elevation. Sections that are unavailable are reported as
  unavailable instead of being simulated.
- It deliberately omits computer names, user names, serial numbers, full product
  keys, IP/MAC addresses and raw event messages.
- stdout is one JSON object. Errors and warnings are written to stderr by the
  Python runner and never mixed with the JSON document.

Compatibility target: Windows PowerShell 5.1 on Windows 10/11 x64. The runner can
fall back to `pwsh.exe` when Windows PowerShell is unavailable. PowerShell 7 is
not required.
