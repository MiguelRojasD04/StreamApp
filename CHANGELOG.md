# Changelog

Todos los cambios relevantes de **StreamApp** (App Nativa iOS SwiftUI + Backend BFF FastAPI) siguen [Versionado Semántico (SemVer)](https://semver.org/lang/es/).

## [1.7.2] — 2026-12-18
### Corregido
- **Eliminada la pastilla naranja/verde vacía inferior en el detalle (`MediaDetailSheet`):** cuando una película o serie ya está solicitada o disponible (sin temporadas solicitables), se oculta el dock inferior por completo para evitar cápsulas sin acción con texto invisible sobre Liquid Glass tintado en iOS 26/27.
- **Modales de confirmación centrados (`.alert`):** sustituidos los `.confirmationDialog` de `MediaDetailSheet` y `RequestsView` por `.alert` nativos centrados, eliminando el popover flotante desplazado arriba con flecha apuntando a la portada en iOS 26/27.
- **Sincronización inmediata tras borrar desde `Descargas`:** al eliminar una película o serie completa desde `DownloadsView`, se refrescan automáticamente las pestañas `Explorar` y `Pedidos`.

## [1.7.1] — 2026-12-15
### Corregido
- **Borrado físico blindado en qBittorrent (`deleteFiles=true`) antes de limpiar Sonarr/Radarr:**
  - Invertido el orden de ejecución en `DELETE /api/media/{movie|tv}/{id}` y `DELETE /api/downloads/{source}/{id}`: ahora el BFF purga primero qBittorrent (deteniendo los torrents y enviando `/api/v2/torrents/delete` con `deleteFiles=true`), antes de eliminar los registros en la cola de Sonarr/Radarr, evitando que al borrarse primero en *arr queden carpetas completas huérfanas en disco.
  - Compatibilidad CSRF reforzada en qBittorrent v5.x enviando tanto `Origin` como `Referer`, parada previa automática (`/api/v2/torrents/stop` con fallback a `/pause`), trazabilidad en logs y verificación/reintento si algún torrent persiste tras el borrado.
  - Respaldo por nombre exacto del release al cancelar desde Descargas y coincidencia mejorada para títulos de series cortos (3–4 caracteres) y carpetas de packs.
- **Borrado total directo en la pestaña `Pedidos`:** al deslizar o pulsar cancelar sobre una solicitud en `RequestsView`, ahora puedes elegir entre **«Eliminar del servidor (archivos + qBittorrent)»** o **«Cancelar solo el pedido en Seerr»**.

## [1.7.0] — 2026-12-14
### Añadido
- **Forzar importación manual en un toque (`Manual Import` de Radarr y Sonarr):**
  - Nuevos endpoints en el BFF: `POST /api/downloads/{source}/{item_id}/import` y `POST /api/media/{media_type}/{media_id}/import`, que consultan `/api/v3/manualimport` conservando el `downloadId` exacto, descartan archivos *sample* y lanzan el comando `ManualImport` automático hacia tu biblioteca.
  - Botón directo **«Forzar importación»** en las tarjetas y menú contextual de **Descargas** (incluyendo episodios individuales dentro de grupos de series) y dentro del bloque de diagnóstico de la ficha de detalle (`MediaDetailSheet`) cuando Radarr/Sonarr frena una descarga completada por nombre de archivo o coincidencia por ID (`Manual Import required`).

## [1.6.2] — 2026-12-13
### Corregido
- **Conexión HTTP por Tailscale (`100.x.y.z`):** eliminada la clave `NSAllowsLocalNetworking` de `Info.plist` (en iOS, tener `NSAllowsLocalNetworking=true` junto a `NSAllowsArbitraryLoads=true` hace que iOS ignore `NSAllowsArbitraryLoads` y bloquee conexiones HTTP hacia IPs `100.64.0.0/10` de Tailscale con error de App Transport Security). Ahora funcionan tanto LAN (`192.168.x.x`) como Tailscale (`100.x.y.z`) por HTTP y HTTPS.

## [1.6.1] — 2026-12-11
### Corregido
- **Eliminado el parpadeo en las etiquetas `No disponible` y badges del catálogo (`Explorar`):**
  - Sustituidos los fondos `.ultraThinMaterial` apilados sobre pósters en `LazyVGrid` (`MediaStatusPill`, estrella de nota y badges del Hero) por cápsulas oscuras translúcidas estables sin muestreo dinámico de `CABackdropLayer` ni animaciones implícitas (`.transaction { $0.animation = nil }`).
  - Optimizado el polling en segundo plano de `DownloadsViewModel` para no disparar redibujados ni animaciones cada 15 s sobre la pestaña `Explorar` cuando la lista de descargas no ha cambiado.

## [1.6.0] — 2026-12-09
### Añadido
- **Selector de calidad `HD (1080p)` / `4K (2160p)` al solicitar películas y series:**
  - Nuevo selector interactivo en la ficha de detalle (`MediaDetailSheet`) que recuerda tu preferencia y actualiza el botón de solicitud (`Solicitar película en 4K` / `Solicitar 2 temp. en HD`), además de opciones rápidas en el menú contextual de películas.
  - Enrutamiento inteligente en el BFF (`POST /api/request`): detecta automáticamente si Seerr tiene un servidor 4K dedicado o si usa una instancia única de Radarr/Sonarr con perfiles de calidad (`HD-1080p` vs `Ultra-HD` / `4K` / `2160p`), con soporte opcional para forzar IDs en `.env` (`RADARR_HD_PROFILE_ID`, `RADARR_4K_PROFILE_ID`, `SONARR_HD_PROFILE_ID`, `SONARR_4K_PROFILE_ID`).
  - Etiqueta de calidad **`4K`** / **`HD`** en cada tarjeta de la pestaña **Pedidos**.
- **Agrupación de capítulos por serie en `Descargas`:**
  - Cuando Sonarr descarga varios episodios independientes de una misma serie, se agrupan automáticamente en una sola tarjeta desplegable (`SeriesDownloadGroupCardView`) con contador de capítulos, progreso combinado, velocidad agregada, ETA global, avisos resumidos y botón **«Cancelar todos»**.
  - Al pulsar sobre la serie se despliega la lista ordenada de capítulos (`S01E01`, `S01E02`, …) con su progreso individual, alertas y botón de cancelación por episodio.

## [1.5.1] — 2026-12-09
### Corregido
- **Toasts y errores visibles dentro de la ficha de detalle (`MediaDetailSheet`):** solucionado el problema por el que los avisos de error/éxito quedaban ocultos detrás del `.sheet()` modal de SwiftUI; ahora se muestran encima de la ficha junto a un banner de error explícito si Seerr rechaza una solicitud.
- **Compatibilidad de solicitudes de series con Seerr 3.5+:** el BFF resuelve automáticamente `tvdbId` al solicitar series (`POST /api/request`) y registra en logs cualquier error exacto devuelto por Seerr.

## [1.5.0] — 2026-12-09
### Añadido
- **Diagnóstico inteligente de `Procesando` (¿qué falta?):**
  - En la ficha de detalle (`GET /api/media/{movie|tv}/{id}`) se muestra ahora un bloque **Estado en el servidor** que indica el motivo exacto: descargando (`%` + velocidad), atascada al importar (`statusMessages`), sin fuentes en qBittorrent, aún no estrenada en digital/emisión, sin release válido en indexadores, episodios exactos faltantes (`S02E05`, `S02E06`...) o ya descargada esperando sincronización con Jellyfin.
  - En cada tarjeta de la pestaña **Pedidos** (`GET /api/requests`) aparece directamente el motivo resumido de por qué sigue en proceso.
  - Nuevo endpoint `POST /api/media/{movie|tv}/{id}/search` y botón **«Buscar ahora en Radarr / Sonarr»** en iOS para relanzar la búsqueda manual con un toque.
### Mejorado
- **Borrado total exhaustivo en qBittorrent (incluyendo torrents en seeding/completados):** al eliminar una película o serie (desde la ficha o desde Descargas con `deleteMedia=true`), el BFF consulta tanto la cola activa como el **historial completo** de Radarr/Sonarr (`/api/v3/history/movie` y `/api/v3/history/series`) y un respaldo por nombre/categoría para purgar **todos** los torrents asociados y sus archivos del disco en qBittorrent (`deleteFiles=true`).

## [1.4.0] — 2026-12-08
### Añadido
- **Nueva pestaña `Pedidos` (Solicitudes):** muestra todas las películas y series solicitadas en Seerr con su estado en tiempo real (`Disponible`, `Parcial`, `Procesando`, `Pendiente`, `Rechazada`), póster, temporadas solicitadas, fecha relativa y usuario.
- **Filtros rápidos y contadores** (`Todas`, `En proceso`, `Disponibles`) + acceso directo a la ficha de detalle para gestionar temporadas o eliminar por completo del servidor.
- **Endpoints REST en el BFF:** `GET /api/requests` (enriquecido en paralelo con metadatos TMDB desde Seerr) y `DELETE /api/requests/{id}` para cancelar solicitudes concretas.
- **Publicación directa del `.ipa` en GitHub Releases** (sin doble ZIP, descarga directa a Feather en iPhone).

## [1.3.0] — 2026-12-08
### Añadido
- **Borrado completo del servidor (`DELETE /api/media/{movie|tv}/{id}`):** elimina películas/series de Radarr/Sonarr borrando los archivos del disco (`deleteFiles=true`), cancela descargas activas en cola/qBittorrent y limpia el registro en Seerr.
- **Borrado completo desde Descargas (`deleteMedia=true`):** nuevo tercer switch en el modal de cancelación para eliminar la serie/película entera del servidor además del torrent.
- **Bloque "Eliminar película/serie del servidor"** con diálogo de confirmación nativo dentro de la ficha de detalle en iOS.
- **Control de versiones unificado (`VERSION` + `CHANGELOG.md`):**
  - El BFF lee automáticamente la versión desde `VERSION` y la expone en `/api/health`.
  - La app iOS muestra en **Ajustes** la versión/build instalada (`CFBundleShortVersionString` + `CFBundleVersion`) junto a la versión del BFF conectado.
  - GitHub Actions nombra cada artifact y archivo `.ipa` con su versión y número de build (`StreamApp-vX.Y.Z-bN-unsigned.ipa`).

## [1.2.0] — 2026-12-08
### Mejorado
- **Barra inferior Liquid Glass siempre visible** (`.tabBarMinimizeBehavior(.never)` en iOS 26/27).
- **Avisos (toasts) descartables deslizando hacia arriba** con gesto fluido y botón rápido `Ajustes` cuando falta la URL de Tailscale.
- **Sinopsis plegable (`Leer más / Leer menos`)** en el detalle para ver las temporadas al instante.
### Añadido
- **Paginación (`Cargar más resultados`)** y filtro rápido `Sin pedir` en Explorar.
- **Menú contextual nativo** (mantener pulsado) para solicitar películas en 1 toque, copiar título/release o cancelar descargas.
- **Progreso global** en el Bento de Descargas y botón `Explorar catálogo` en estado vacío.

## [1.1.0] — 2026-12-08
### Corregido
- Corregido el desbordamiento horizontal de imágenes `16:9` y tarjetas en iPhone 13 y pantallas compactas (`375pt–440pt`).
- Eliminada la doble burbuja Liquid Glass en los botones de barra superior (`Casa / Tailscale` y `✕`).
- Alineación exacta de altura en la cabecera Bento de Descargas.

## [1.0.0] — 2026-12-08
### Añadido
- Primera versión completa de **StreamApp**:
  - Backend BFF en FastAPI + Docker (`Seerr`, `Radarr`, `Sonarr`, `qBittorrent`) con seguridad opcional `APP_TOKEN` (`X-App-Token`).
  - App nativa iOS 17+ / Liquid Glass (iOS 26/27) en SwiftUI con perfiles rápidos `Casa (LAN)` y `Fuera (Tailscale)`, buscador con *debounce* de 400 ms, selector de temporadas y monitor de descargas en vivo cada 3 s.
  - Workflow de GitHub Actions en `macos-26` para compilar `StreamApp-unsigned.ipa` sin Mac físico.
