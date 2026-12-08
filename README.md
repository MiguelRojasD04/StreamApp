# StreamApp — App Nativa iOS (SwiftUI) + Backend BFF (FastAPI)

Aplicación **100% nativa para iPhone en SwiftUI** (Dark Mode) respaldada por un **BFF ligero en FastAPI/Docker** que protege todas tus API Keys y unifica `Seerr`, `Radarr`, `Sonarr` y `qBittorrent`.

## Arquitectura del Repositorio

```text
StreamApp/
├── .github/workflows/
│   └── build-ipa.yml               # Compila StreamApp-unsigned.ipa en macos-15 sin Mac físico
├── Dockerfile                      # Contenedor BFF FastAPI (python:3.12-slim, no-root, healthcheck)
├── docker-compose.snippet.yml      # Bloque listo para tu stack en /opt/media-stack/
├── .env.example                    # Variables de entorno (ninguna clave se expone al iPhone)
├── requirements.txt
├── app/                            # Backend BFF (FastAPI + HTTPX asíncrono)
│   ├── main.py
│   ├── config.py
│   ├── schemas/{media.py,downloads.py,health.py}
│   ├── clients/{base.py,seerr_client.py,arr_client.py,qbittorrent_client.py}
│   ├── services/{media_service.py,downloads_service.py}
│   └── routers/{media.py,downloads.py,health.py}
├── tests/
│   └── test_api.py
└── ios/                            # App Nativa iOS 17+ en SwiftUI
    ├── project.yml                 # Especificación XcodeGen
    └── StreamApp/
        ├── Info.plist              # Permisos de Red Local + HTTP local (NSAllowsLocalNetworking)
        ├── Assets.xcassets/        # AppIcon 1024x1024 + AccentColor (#0A84FF)
        ├── StreamAppApp.swift
        ├── Models/{MediaModels.swift,DownloadModels.swift,HealthModels.swift}
        ├── Services/{AppSettings.swift,APIClient.swift,Haptics.swift}
        ├── ViewModels/{ExploreViewModel.swift,DownloadsViewModel.swift,ToastManager.swift}
        └── Views/
            ├── MainTabView.swift
            ├── Components/{StatusPillView.swift,AsyncPosterView.swift,MediaCardView.swift,ToastBannerView.swift}
            ├── Explore/{ExploreView.swift,MediaDetailSheet.swift}
            ├── Downloads/{DownloadsView.swift,DownloadCardView.swift,DeleteDownloadSheet.swift}
            └── Settings/SettingsView.swift
```

---

## 1. Despliegue del Backend BFF en LXC 104 (`192.168.18.172`)

1. Copiar el proyecto al LXC 104:
   ```powershell
   scp -r C:\Users\migue\Desktop\StreamApp root@192.168.18.172:/opt/media-stack/streamapp
   ```
2. Crear y rellenar `.env` (rellena `SEERR_API_KEY`, `RADARR_API_KEY`, `SONARR_API_KEY`, `QBIT_USERNAME`, `QBIT_PASSWORD` y opcionalmente `APP_TOKEN`):
   ```bash
   cd /opt/media-stack/streamapp
   cp .env.example .env
   nano .env
   ```
3. Añadir el servicio de `docker-compose.snippet.yml` dentro de `services:` en `/opt/media-stack/docker-compose.yml` (usa la red por defecto del compose junto a `jellyseerr`, `radarr`, `sonarr` y `qbittorrent`) y arrancar:
   ```bash
   cd /opt/media-stack
   docker compose up -d --build streamapp-bff
   ```
4. Verificar conectividad del BFF con los 4 servicios:
   ```bash
   # Si APP_TOKEN está vacío:
   curl -s http://192.168.18.172:8090/api/health | python3 -m json.tool

   # Si configuraste APP_TOKEN en .env:
   curl -s -H "X-App-Token: TU_TOKEN" http://192.168.18.172:8090/api/health | python3 -m json.tool
   ```

---

## 2. Generar y Firmar el `.ipa` para tu iPhone (sin Mac físico)

1. Sube este repositorio a **GitHub** (puede ser un repositorio **privado**).
2. Ve a la pestaña **Actions** → selecciona **Build iOS Unsigned IPA** → pulsa **Run workflow** (o haz `git push` en `main`).
3. En ~2 minutos, descarga el artifact **`StreamApp-unsigned-ipa`** y extrae `StreamApp-unsigned.ipa`.
4. Firma e instala `StreamApp-unsigned.ipa` en tu iPhone con tu herramienta/certificado habitual (AltStore, SideStore, Sideloadly, Signulous, Feather, ESign, etc.).
5. Abre **StreamApp** en tu iPhone:
   * Por defecto usa el perfil **Casa (LAN)** apuntando a `http://192.168.18.172:8090`.
   * En **Ajustes** puedes añadir tu URL de **Fuera (Tailscale / HTTPS)** (ej. `http://100.x.x.x:8090`) y tu `APP_TOKEN` opcional (guardado en Keychain).
   * Desde la barra superior de **Explorar** o **Descargas** podrás alternar con un toque entre **Casa** y **Tailscale**.
