# Service & Auto-Start Configuration (P5-T2)

The Architect includes an auto-start installer and uninstaller supporting Windows Task Scheduler, Linux `systemd --user`, and macOS `launchd`.

## Automated Setup

To register the daemon to launch on user login:
```bash
architect install-service
```

To remove the service and all startup tasks/files:
```bash
architect uninstall-service
```

To check service status:
```bash
architect status
```

---

## Manual OS Setup Steps

### 1. Windows 11 (Primary MVP Target)

#### Option A: Windows Task Scheduler (Recommended)
Open Command Prompt or PowerShell:
```cmd
schtasks /create /tn "ArchitectDaemon" /tr "\"%USERPROFILE%\.venv\Scripts\python.exe\" -m architect.cli daemon start" /sc ONLOGON /f
```
To verify:
```cmd
schtasks /query /tn "ArchitectDaemon"
```
To remove:
```cmd
schtasks /delete /tn "ArchitectDaemon" /f
```

#### Option B: Windows Startup Folder
1. Press `Win + R`, type `shell:startup`, and press Enter.
2. Create a batch file named `ArchitectDaemon.cmd` containing:
   ```cmd
   @echo off
   start "" "D:\Korvus\.venv\Scripts\python.exe" -m architect.cli daemon start
   ```

---

### 2. Linux (systemd user unit)

Create `~/.config/systemd/user/architect.service`:
```ini
[Unit]
Description=The Architect Background Daemon
After=network.target

[Service]
Type=simple
ExecStart=%h/.venv/bin/python -m architect.cli daemon start --foreground
Restart=always
RestartSec=5

[Install]
WantedBy=default.target
```

Enable and start:
```bash
systemctl --user daemon-reload
systemctl --user enable architect.service
systemctl --user start architect.service
```

---

### 3. macOS (launchd)

Create `~/Library/LaunchAgents/com.architect.daemon.plist`:
```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.architect.daemon</string>
    <key>ProgramArguments</key>
    <array>
        <string>/Users/username/.venv/bin/python</string>
        <string>-m</string>
        <string>architect.cli</string>
        <string>daemon</string>
        <string>start</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
</dict>
</plist>
```

Load with launchctl:
```bash
launchctl load ~/Library/LaunchAgents/com.architect.daemon.plist
```

