# Whisper Web Frontend

Frontend source cho Web UI, su dung:

- React + TypeScript + Vite
- Tailwind CSS v4
- shadcn/ui (Radix primitives)

## Cau truc

- `src/`: source frontend
- `vite.config.ts`: build thang ra `../whisper_web/static`

`whisper_web/static` la build artifact duoc backend Python serve. Khong sua tay truc tiep trong thu muc nay.

## Lenh dung

```powershell
cd D:\HardSkills\AuraNote\whisper\whisper_web\frontend
npm install
npm run lint
npm run build:static
```

Sau khi build xong, chay backend:

```powershell
cd D:\HardSkills\AuraNote\whisper
python -m whisper_web.server
```

## Luu y deploy

- Neu source frontend thay doi, bat buoc build lai de cap nhat `whisper_web/static`.
- Package Python da duoc cau hinh de dong goi static files trong `whisper_web/static`.
