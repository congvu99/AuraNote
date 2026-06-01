# Huong dan chay UI AuraNote Whisper

Tai lieu nay chi tap trung vao UI web.

## 1) Cau truc UI hien tai

- Frontend source: `whisper_web/frontend`
- Frontend build output: `whisper_web/static`
- Backend serve UI + API: `python -m whisper_web.server`

## 2) Chay UI de su dung

Mo PowerShell tai thu muc repo:

```powershell
cd D:\HardSkills\AuraNote\whisper
$env:PYTHONUTF8 = "1"
$env:Path = "$PWD\.tools\ffmpeg-8.1.1-essentials_build\bin;$env:Path"
.\.venv\Scripts\Activate.ps1
python -m whisper_web.server
```

Mo trinh duyet:

```text
http://127.0.0.1:8765
```

## 3) Chinh sua UI (React + shadcn) va build lai

Khi sua code frontend, bat buoc build lai static:

```powershell
cd D:\HardSkills\AuraNote\whisper\whisper_web\frontend
npm install
npm run lint
npm run build
```

Sau do quay ve root repo va chay lai server:

```powershell
cd D:\HardSkills\AuraNote\whisper
python -m whisper_web.server
```

## 4) Du lieu va cache

- Job output: `outputs\web`
- Model cache: `outputs\models`

Luu y:

- Moi model tai 1 lan dau vao `outputs\models`.
- Lan sau dung lai cache, khong tai lai (tru khi ban xoa thu muc cache).

## 5) Loi thuong gap

- `Web UI static assets not found`:
  - Ban chua build frontend.
  - Chay `npm run build` trong `whisper_web/frontend`.

- `A job is already running`:
  - Dang co job `downloading/queued/running`.
  - Huy job hien tai hoac cho job xong roi tao job moi.

- UI khong cap nhat sau khi build:
  - Hard refresh trinh duyet (`Ctrl + F5`).
