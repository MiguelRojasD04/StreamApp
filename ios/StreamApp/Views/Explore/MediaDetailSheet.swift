import SwiftUI

struct MediaDetailSheet: View {
    @Environment(\.dismiss) private var dismiss
    @EnvironmentObject private var settings: AppSettings
    @EnvironmentObject private var toast: ToastManager

    let mediaType: MediaType
    let mediaId: Int
    let previewTitle: String
    let onRequested: () -> Void

    @State private var detail: MediaDetailResponse?
    @State private var isLoading: Bool = true
    @State private var isSubmitting: Bool = false
    @State private var isDeletingMedia: Bool = false
    @State private var isSearchingArr: Bool = false
    @State private var isForcingImport: Bool = false
    @State private var showDeleteConfirmation: Bool = false
    @State private var errorMessage: String?
    @State private var actionErrorMessage: String?
    @State private var selectedSeasons: Set<Int> = []
    @State private var selectedQuality: RequestQuality = .hd
    @State private var isSynopsisExpanded: Bool = false

    var body: some View {
        ZStack(alignment: .top) {
            NavigationStack {
                Group {
                    if isLoading {
                        VStack(spacing: 14) {
                            ProgressView()
                                .controlSize(.large)
                            Text("Cargando \(previewTitle)...")
                                .font(.subheadline)
                                .foregroundStyle(.secondary)
                        }
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                        .background(Color.black)
                    } else if let error = errorMessage {
                        ContentUnavailableView {
                            Label("Error al cargar", systemImage: "exclamationmark.triangle")
                        } description: {
                            Text(error)
                        } actions: {
                            Button("Reintentar") {
                                Task { await loadDetail() }
                            }
                            .buttonStyle(.borderedProminent)
                        }
                        .background(Color.black)
                    } else if let detail {
                        detailScrollContent(detail)
                    }
                }
                .background(Color.black)
                .toolbar {
                    ToolbarItem(placement: .topBarTrailing) {
                        closeToolbarButton
                    }
                }
                .toolbarBackground(.hidden, for: .navigationBar)
                .onAppear {
                    selectedQuality = settings.preferredQuality
                }
                .task {
                    await loadDetail()
                }
            }

            // Los .sheet() de SwiftUI se presentan encima de MainTabView: renderizar aquí el toast
            // garantiza que errores y confirmaciones siempre se vean dentro del detalle.
            if let message = toast.current {
                ToastBannerView(
                    message: message,
                    onDismiss: { toast.dismiss() },
                    onAction: message.actionTitle != nil ? { toast.triggerAction(for: message) } : nil
                )
                .padding(.top, 14)
                .transition(.move(edge: .top).combined(with: .opacity))
                .zIndex(100)
            }
        }
        .presentationDragIndicator(.visible)
        .presentationCornerRadius(28)
    }

    @ViewBuilder
    private var closeToolbarButton: some View {
        // En iOS 26/27 el ToolbarItem ya envuelve el botón en su círculo Liquid Glass nativo
        #if compiler(>=6.2)
        if #available(iOS 26.0, *) {
            Button {
                Haptics.light()
                dismiss()
            } label: {
                Image(systemName: "xmark")
                    .font(.system(size: 14, weight: .semibold))
            }
        } else {
            legacyCloseButton
        }
        #else
        legacyCloseButton
        #endif
    }

    private var legacyCloseButton: some View {
        Button {
            Haptics.light()
            dismiss()
        } label: {
            Image(systemName: "xmark")
                .font(.system(size: 13, weight: .bold))
                .foregroundStyle(.white.opacity(0.92))
                .frame(width: 30, height: 30)
                .background(.ultraThinMaterial, in: Circle())
                .overlay(Circle().strokeBorder(Color.white.opacity(0.18), lineWidth: 0.6))
        }
    }

    @ViewBuilder
    private func detailScrollContent(_ detail: MediaDetailResponse) -> some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                // Hero Backdrop estrictamente acotado al ancho de pantalla (cero desbordamiento horizontal)
                ZStack(alignment: .bottomLeading) {
                    backdropHeader(detail)

                    HStack(alignment: .bottom, spacing: 14) {
                        AsyncPosterView(urlString: detail.posterUrl, mediaType: detail.mediaType)
                            .frame(width: 92, height: 138)
                            .clipShape(RoundedRectangle(cornerRadius: 15, style: .continuous))
                            .overlay(
                                RoundedRectangle(cornerRadius: 15, style: .continuous)
                                    .strokeBorder(AppleTheme.specularBorder, lineWidth: 0.9)
                            )
                            .shadow(color: .black.opacity(0.65), radius: 14, y: 6)

                        VStack(alignment: .leading, spacing: 6) {
                            MediaStatusPill(
                                availability: detail.availability,
                                label: detail.availabilityLabel
                            )

                            Text(detail.title)
                                .font(.system(.title2, design: .default).weight(.bold))
                                .foregroundStyle(.white)
                                .lineLimit(3)
                                .fixedSize(horizontal: false, vertical: true)

                            HStack(spacing: 6) {
                                Text(metadataSummary(detail))
                                    .font(.system(.caption, design: .rounded).weight(.medium))
                                    .foregroundStyle(.white.opacity(0.75))
                                    .lineLimit(1)
                                    .minimumScaleFactor(0.85)

                                if let rating = detail.rating {
                                    HStack(spacing: 3) {
                                        Image(systemName: "star.fill")
                                            .font(.system(size: 9.5, weight: .bold))
                                            .foregroundStyle(.yellow)
                                        Text(String(format: "%.1f", rating))
                                            .font(.system(.caption, design: .rounded).weight(.bold))
                                            .monospacedDigit()
                                            .foregroundStyle(.yellow)
                                    }
                                    .padding(.horizontal, 6)
                                    .padding(.vertical, 2)
                                    .background(Color.yellow.opacity(0.14), in: Capsule())
                                    .fixedSize()
                                }
                            }
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.bottom, 2)
                    }
                    .padding(.horizontal, 16)
                    .padding(.bottom, 6)
                }

                VStack(alignment: .leading, spacing: 18) {
                    // Géneros
                    if !detail.genres.isEmpty {
                        ScrollView(.horizontal, showsIndicators: false) {
                            HStack(spacing: 8) {
                                ForEach(detail.genres.prefix(5), id: \.self) { genre in
                                    Text(genre)
                                        .font(.system(.caption, design: .rounded).weight(.medium))
                                        .foregroundStyle(.white.opacity(0.88))
                                        .padding(.horizontal, 11)
                                        .padding(.vertical, 5.5)
                                        .background(AppleTheme.surfaceElevated, in: Capsule())
                                        .overlay(
                                            Capsule().strokeBorder(Color.white.opacity(0.08), lineWidth: 0.6)
                                        )
                                }
                            }
                        }
                    }

                    // Diagnóstico en tiempo real: explica exactamente por qué está en Procesando / qué falta
                    if let diag = detail.diagnostic {
                        diagnosticCard(diag, detail: detail)
                    }

                    // Error explícito de solicitud/borrado si Seerr rechazó la acción
                    if let actionError = actionErrorMessage {
                        HStack(alignment: .top, spacing: 10) {
                            Image(systemName: "exclamationmark.octagon.fill")
                                .foregroundStyle(AppleTheme.red)
                            VStack(alignment: .leading, spacing: 2) {
                                Text("No se pudo completar la acción")
                                    .font(.caption.weight(.bold))
                                    .foregroundStyle(AppleTheme.red)
                                Text(actionError)
                                    .font(.caption)
                                    .foregroundStyle(.white.opacity(0.88))
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                            Spacer(minLength: 4)
                            Button {
                                actionErrorMessage = nil
                            } label: {
                                Image(systemName: "xmark")
                                    .font(.caption2.weight(.bold))
                                    .foregroundStyle(.secondary)
                            }
                            .buttonStyle(.plain)
                        }
                        .padding(12)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .appleCard(cornerRadius: 16, borderTint: AppleTheme.red)
                    }

                    // Tagline editorial si existe
                    if let tagline = detail.tagline, !tagline.isEmpty {
                        Text("“\(tagline)”")
                            .font(.subheadline.italic())
                            .foregroundStyle(.white.opacity(0.65))
                    }

                    // Sinopsis plegable para que las temporadas sean visibles de inmediato en iPhone
                    VStack(alignment: .leading, spacing: 7) {
                        Text("Sinopsis")
                            .appleSectionHeader()
                        let overviewText = detail.overview.isEmpty
                            ? "Sin sinopsis disponible en español."
                            : detail.overview
                        let isLongSynopsis = overviewText.count > 220

                        Text(overviewText)
                            .font(.system(.subheadline, design: .default))
                            .foregroundStyle(.white.opacity(0.86))
                            .lineSpacing(4)
                            .lineLimit(isSynopsisExpanded || !isLongSynopsis ? nil : 4)
                            .fixedSize(horizontal: false, vertical: true)

                        if isLongSynopsis {
                            Button {
                                Haptics.selection()
                                withAnimation(.easeInOut(duration: 0.2)) {
                                    isSynopsisExpanded.toggle()
                                }
                            } label: {
                                HStack(spacing: 4) {
                                    Text(isSynopsisExpanded ? "Leer menos" : "Leer más")
                                    Image(systemName: isSynopsisExpanded ? "chevron.up" : "chevron.down")
                                        .font(.system(size: 10, weight: .bold))
                                }
                                .font(.system(.caption, design: .rounded).weight(.semibold))
                                .foregroundStyle(AppleTheme.blue)
                            }
                            .buttonStyle(.plain)
                        }
                    }

                    // Selector de calidad 4K vs HD (películas y series solicitables)
                    if detail.requestable {
                        qualitySelectorSection
                    }

                    // Selector interactivo de temporadas para series
                    if detail.mediaType == .tv {
                        tvSeasonsList(detail)
                    }

                    // Gestión del servidor: eliminar por completo cuando ya existe/está solicitada
                    if detail.availability != .unavailable {
                        deleteFromServerSection(detail)
                    }
                }
                .padding(.horizontal, 16)
                .padding(.bottom, 28)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .ignoresSafeArea(edges: .top)
        .safeAreaInset(edge: .bottom) {
            stickyActionDock(detail)
        }
        .confirmationDialog(
            "¿Eliminar «\(detail.title)» del servidor?",
            isPresented: $showDeleteConfirmation,
            titleVisibility: .visible
        ) {
            Button("Eliminar por completo y borrar archivos", role: .destructive) {
                Task { await deleteMediaFromServer(detail) }
            }
            Button("Cancelar", role: .cancel) {}
        } message: {
            Text(
                "Se borrará de \(detail.mediaType == .movie ? "Radarr" : "Sonarr") junto a sus archivos en disco, se eliminarán TODOS sus torrents (activos y en seeding) de qBittorrent y se limpiará en Seerr."
            )
        }
    }

    @ViewBuilder
    private func backdropHeader(_ detail: MediaDetailResponse) -> some View {
        // Color.clear impide que `.scaledToFill()` ensanche el ScrollView en iPhone 13 / SE / Pro
        Color.clear
            .frame(height: 248)
            .overlay {
                ZStack {
                    LinearGradient(
                        colors: [AppleTheme.blue.opacity(0.32), Color(white: 0.08), .black],
                        startPoint: .topLeading,
                        endPoint: .bottom
                    )

                    if let backdrop = detail.backdropUrl ?? detail.posterUrl, let url = URL(string: backdrop) {
                        AsyncImage(url: url, transaction: Transaction(animation: .easeInOut(duration: 0.25))) { phase in
                            if case .success(let image) = phase {
                                image
                                    .resizable()
                                    .scaledToFill()
                            }
                        }
                    }
                }
            }
            .overlay {
                LinearGradient(
                    stops: [
                        .init(color: .black.opacity(0.20), location: 0.0),
                        .init(color: .black.opacity(0.45), location: 0.45),
                        .init(color: .black.opacity(0.90), location: 0.82),
                        .init(color: .black, location: 1.0),
                    ],
                    startPoint: .top,
                    endPoint: .bottom
                )
            }
            .clipped()
    }

    private var qualitySelectorSection: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("Calidad de descarga")
                    .appleSectionHeader()
                Spacer(minLength: 8)
                Text(selectedQuality == .uhd4k ? "Ultra HD" : "Full HD")
                    .font(.system(.caption, design: .rounded).weight(.semibold))
                    .foregroundStyle(selectedQuality == .uhd4k ? Color(red: 0.78, green: 0.68, blue: 1.0) : AppleTheme.blue)
            }

            HStack(spacing: 10) {
                ForEach(RequestQuality.allCases) { option in
                    let isSelected = selectedQuality == option
                    let accent: Color = option == .uhd4k ? AppleTheme.indigo : AppleTheme.blue

                    Button {
                        Haptics.selection()
                        withAnimation(.easeInOut(duration: 0.18)) {
                            selectedQuality = option
                            settings.preferredQuality = option
                        }
                    } label: {
                        HStack(spacing: 10) {
                            ZStack {
                                RoundedRectangle(cornerRadius: 10, style: .continuous)
                                    .fill(isSelected ? accent.opacity(0.24) : Color.white.opacity(0.06))
                                    .frame(width: 34, height: 34)
                                Image(systemName: option.systemImage)
                                    .font(.system(size: 15, weight: .semibold))
                                    .foregroundStyle(isSelected ? (option == .uhd4k ? Color(red: 0.78, green: 0.68, blue: 1.0) : AppleTheme.blue) : .secondary)
                            }

                            VStack(alignment: .leading, spacing: 2) {
                                Text(option.titleLabel)
                                    .font(.system(.subheadline, design: .rounded).weight(.bold))
                                    .foregroundStyle(isSelected ? .white : .white.opacity(0.75))
                                    .lineLimit(1)
                                    .minimumScaleFactor(0.85)
                                Text(option == .uhd4k ? "Máxima nitidez" : "Más ligero")
                                    .font(.system(size: 11, weight: .medium, design: .rounded))
                                    .foregroundStyle(.secondary)
                                    .lineLimit(1)
                            }

                            Spacer(minLength: 0)
                        }
                        .padding(.horizontal, 11)
                        .padding(.vertical, 10)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(
                            isSelected ? accent.opacity(0.16) : AppleTheme.surface,
                            in: RoundedRectangle(cornerRadius: 16, style: .continuous)
                        )
                        .overlay(
                            RoundedRectangle(cornerRadius: 16, style: .continuous)
                                .strokeBorder(
                                    isSelected ? accent.opacity(0.65) : Color.white.opacity(0.09),
                                    lineWidth: isSelected ? 1.2 : 0.7
                                )
                        )
                    }
                    .buttonStyle(AppleScaleButtonStyle(pressedScale: 0.96))
                }
            }
        }
    }

    @ViewBuilder
    private func tvSeasonsList(_ detail: MediaDetailResponse) -> some View {
        let requestableSeasons = detail.seasons.filter(\.requestable)
        let allSelected = !requestableSeasons.isEmpty && selectedSeasons.count == requestableSeasons.count

        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("Temporadas")
                    .appleSectionHeader()
                Spacer(minLength: 8)
                if !requestableSeasons.isEmpty {
                    Button(allSelected ? "Deseleccionar todas" : "Seleccionar todas") {
                        Haptics.selection()
                        withAnimation(.easeInOut(duration: 0.16)) {
                            if allSelected {
                                selectedSeasons.removeAll()
                            } else {
                                selectedSeasons = Set(requestableSeasons.map(\.seasonNumber))
                            }
                        }
                    }
                    .font(.system(.caption, design: .rounded).weight(.semibold))
                    .foregroundStyle(AppleTheme.blue)
                    .lineLimit(1)
                    .minimumScaleFactor(0.85)
                }
            }

            VStack(spacing: 0) {
                ForEach(Array(detail.seasons.enumerated()), id: \.element.id) { index, season in
                    let isSelected = selectedSeasons.contains(season.seasonNumber)

                    Button {
                        guard season.requestable else { return }
                        Haptics.selection()
                        withAnimation(.easeInOut(duration: 0.15)) {
                            if isSelected {
                                selectedSeasons.remove(season.seasonNumber)
                            } else {
                                selectedSeasons.insert(season.seasonNumber)
                            }
                        }
                    } label: {
                        HStack(spacing: 12) {
                            Image(
                                systemName: !season.requestable
                                    ? (season.availability == .available ? "checkmark.circle.fill" : "clock.fill")
                                    : (isSelected ? "checkmark.circle.fill" : "circle")
                            )
                            .font(.system(size: 21))
                            .foregroundStyle(
                                !season.requestable
                                    ? (season.availability == .available ? AppleTheme.green.opacity(0.75) : AppleTheme.orange.opacity(0.75))
                                    : (isSelected ? AppleTheme.blue : .white.opacity(0.35))
                            )

                            VStack(alignment: .leading, spacing: 2) {
                                Text(season.name)
                                    .font(.system(.subheadline, design: .default).weight(.semibold))
                                    .foregroundStyle(.white)
                                    .lineLimit(1)
                                Text(seasonSubtitle(season))
                                    .font(.system(.caption, design: .rounded))
                                    .foregroundStyle(.secondary)
                                    .lineLimit(1)
                            }

                            Spacer(minLength: 6)

                            MediaStatusPill(
                                availability: season.availability,
                                label: season.availabilityLabel
                            )
                        }
                        .padding(.horizontal, 14)
                        .padding(.vertical, 12.5)
                        .background(isSelected && season.requestable ? AppleTheme.blue.opacity(0.13) : Color.clear)
                        .opacity(season.requestable ? 1.0 : 0.62)
                    }
                    .buttonStyle(.plain)
                    .disabled(!season.requestable)

                    if index < detail.seasons.count - 1 {
                        Divider()
                            .overlay(Color.white.opacity(0.08))
                            .padding(.leading, 48)
                    }
                }
            }
            .appleCard(cornerRadius: 20)
        }
    }

    @ViewBuilder
    private func diagnosticCard(_ diag: MediaDiagnostic, detail: MediaDetailResponse) -> some View {
        let tint = diagnosticTint(diag.stage)
        let arrName = detail.mediaType == .movie ? "Radarr" : "Sonarr"

        VStack(alignment: .leading, spacing: 11) {
            HStack(alignment: .top, spacing: 10) {
                ZStack {
                    RoundedRectangle(cornerRadius: 10, style: .continuous)
                        .fill(tint.opacity(0.18))
                        .frame(width: 34, height: 34)
                    Image(systemName: diag.stage.systemImage)
                        .font(.system(size: 16, weight: .semibold))
                        .foregroundStyle(tint)
                }

                VStack(alignment: .leading, spacing: 3) {
                    Text("ESTADO EN EL SERVIDOR")
                        .font(.system(size: 10, weight: .bold, design: .rounded))
                        .tracking(0.6)
                        .foregroundStyle(tint)

                    Text(diag.headline)
                        .font(.system(.subheadline, design: .default).weight(.bold))
                        .foregroundStyle(.white)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }

            Text(diag.detail)
                .font(.caption)
                .foregroundStyle(.white.opacity(0.82))
                .lineSpacing(3)
                .fixedSize(horizontal: false, vertical: true)

            // Contadores de episodios para series
            if detail.mediaType == .tv && (diag.airedEpisodesCount > 0 || diag.upcomingEpisodesCount > 0) {
                HStack(spacing: 8) {
                    Label("\(diag.downloadedEpisodesCount)/\(diag.airedEpisodesCount) emitidos", systemImage: "checkmark.circle.fill")
                        .font(.system(size: 11, weight: .semibold, design: .rounded))
                        .foregroundStyle(.white.opacity(0.88))
                        .padding(.horizontal, 9)
                        .padding(.vertical, 4)
                        .background(Color.white.opacity(0.08), in: Capsule())

                    if diag.upcomingEpisodesCount > 0 {
                        Label("\(diag.upcomingEpisodesCount) por emitir", systemImage: "calendar")
                            .font(.system(size: 11, weight: .semibold, design: .rounded))
                            .foregroundStyle(Color(red: 0.64, green: 0.66, blue: 1.0))
                            .padding(.horizontal, 9)
                            .padding(.vertical, 4)
                            .background(AppleTheme.indigo.opacity(0.18), in: Capsule())
                    }
                }
            }

            // Episodios exactos que faltan (ej. S02E05, S02E06...)
            if !diag.missingEpisodes.isEmpty {
                VStack(alignment: .leading, spacing: 6) {
                    Text("FALTAN POR DESCARGAR")
                        .font(.system(size: 9.5, weight: .bold, design: .rounded))
                        .tracking(0.6)
                        .foregroundStyle(.secondary)

                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: 6) {
                            ForEach(diag.missingEpisodes, id: \.self) { code in
                                Text(code)
                                    .font(.system(size: 11, weight: .bold, design: .rounded))
                                    .monospacedDigit()
                                    .foregroundStyle(AppleTheme.orange)
                                    .padding(.horizontal, 8)
                                    .padding(.vertical, 4)
                                    .background(AppleTheme.orange.opacity(0.15), in: Capsule())
                            }
                            if diag.missingEpisodesTotal > diag.missingEpisodes.count {
                                Text("+\(diag.missingEpisodesTotal - diag.missingEpisodes.count) más")
                                    .font(.system(size: 11, weight: .semibold, design: .rounded))
                                    .foregroundStyle(.secondary)
                                    .padding(.horizontal, 8)
                                    .padding(.vertical, 4)
                                    .background(Color.white.opacity(0.08), in: Capsule())
                            }
                        }
                    }
                }
            }

            // Avisos específicos de importación en cola
            if !diag.queueWarnings.isEmpty {
                VStack(alignment: .leading, spacing: 4) {
                    ForEach(diag.queueWarnings, id: \.self) { msg in
                        Text("• \(msg)")
                            .font(.caption2)
                            .foregroundStyle(AppleTheme.orange)
                    }
                }
                .padding(10)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(Color.black.opacity(0.45), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
            }

            // Botón de acción directa para forzar importación cuando está atascada al 100 %
            if diag.canForceImport == true {
                Button {
                    Haptics.medium()
                    Task { await forceManualImport(detail) }
                } label: {
                    HStack(spacing: 6) {
                        if isForcingImport {
                            ProgressView().tint(.white).controlSize(.small)
                            Text("Forzando importación en \(arrName)...")
                        } else {
                            Image(systemName: "square.and.arrow.down.on.square.fill")
                            Text("Forzar importación en \(arrName)")
                        }
                    }
                    .font(.system(.caption, design: .rounded).weight(.bold))
                    .foregroundStyle(.white)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 10)
                    .background(
                        LinearGradient(
                            colors: [AppleTheme.green.opacity(0.90), AppleTheme.orange.opacity(0.85)],
                            startPoint: .leading,
                            endPoint: .trailing
                        ),
                        in: Capsule()
                    )
                }
                .buttonStyle(AppleScaleButtonStyle(pressedScale: 0.96))
                .disabled(isForcingImport || isSearchingArr || isDeletingMedia)
            }

            // Botón de acción directa para relanzar la búsqueda en Radarr/Sonarr
            if diag.canTriggerSearch {
                Button {
                    Haptics.medium()
                    Task { await triggerManualSearch(detail) }
                } label: {
                    HStack(spacing: 6) {
                        if isSearchingArr {
                            ProgressView().tint(.white).controlSize(.small)
                            Text("Buscando en \(arrName)...")
                        } else {
                            Image(systemName: "magnifyingglass")
                            Text("Buscar ahora en \(arrName)")
                        }
                    }
                    .font(.system(.caption, design: .rounded).weight(.bold))
                    .foregroundStyle(.white)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 10)
                    .background(tint.opacity(0.85), in: Capsule())
                }
                .buttonStyle(AppleScaleButtonStyle(pressedScale: 0.96))
                .disabled(isSearchingArr || isForcingImport || isDeletingMedia)
            }
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .appleCard(cornerRadius: 18, borderTint: tint)
    }

    private func diagnosticTint(_ stage: DiagnosticStage) -> Color {
        switch stage {
        case .downloading: return AppleTheme.cyan
        case .importBlocked, .notInArr: return AppleTheme.red
        case .stalled, .missingRelease, .unmonitored, .pendingApproval: return AppleTheme.orange
        case .unreleased: return AppleTheme.indigo
        case .waitingSync, .complete: return AppleTheme.green
        }
    }

    @ViewBuilder
    private func deleteFromServerSection(_ detail: MediaDetailResponse) -> some View {
        let arrName = detail.mediaType == .movie ? "Radarr" : "Sonarr"
        let noun = detail.mediaType == .movie ? "película" : "serie"

        VStack(alignment: .leading, spacing: 10) {
            Text("Gestión del servidor")
                .appleSectionHeader()

            Button(role: .destructive) {
                Haptics.warning()
                showDeleteConfirmation = true
            } label: {
                HStack(spacing: 12) {
                    ZStack {
                        RoundedRectangle(cornerRadius: 10, style: .continuous)
                            .fill(AppleTheme.red.opacity(0.18))
                            .frame(width: 36, height: 36)
                        if isDeletingMedia {
                            ProgressView().tint(AppleTheme.red)
                        } else {
                            Image(systemName: "trash.fill")
                                .font(.system(size: 15, weight: .semibold))
                                .foregroundStyle(AppleTheme.red)
                        }
                    }

                    VStack(alignment: .leading, spacing: 2) {
                        Text(isDeletingMedia ? "Eliminando del servidor..." : "Eliminar \(noun) del servidor")
                            .font(.system(.subheadline, design: .default).weight(.semibold))
                            .foregroundStyle(AppleTheme.red)
                        Text("Borra archivos en disco (\(arrName)), TODOS los torrents en qBittorrent y Seerr.")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }

                    Spacer(minLength: 4)

                    Image(systemName: "chevron.right")
                        .font(.caption.weight(.bold))
                        .foregroundStyle(AppleTheme.red.opacity(0.6))
                }
                .padding(14)
                .appleCard(cornerRadius: 18, borderTint: AppleTheme.red)
            }
            .buttonStyle(AppleScaleButtonStyle())
            .disabled(isDeletingMedia || isSubmitting)
        }
    }

    @ViewBuilder
    private func stickyActionDock(_ detail: MediaDetailResponse) -> some View {
        Group {
            if detail.mediaType == .movie {
                movieDockAction(detail)
            } else {
                tvDockAction(detail)
            }
        }
        .padding(.horizontal, 16)
        .padding(.top, 10)
        .padding(.bottom, 12)
        .background(
            LinearGradient(
                colors: [.black.opacity(0), .black.opacity(0.78), .black],
                startPoint: .top,
                endPoint: .bottom
            )
            .ignoresSafeArea(edges: .bottom)
        )
    }

    @ViewBuilder
    private func movieDockAction(_ detail: MediaDetailResponse) -> some View {
        if detail.requestable {
            let ctaTint: Color = selectedQuality == .uhd4k ? AppleTheme.indigo : AppleTheme.blue
            Button {
                Haptics.medium()
                Task { await submitRequest(detail) }
            } label: {
                HStack(spacing: 8) {
                    if isSubmitting {
                        ProgressView().tint(.white)
                        Text("Enviando solicitud...")
                    } else {
                        Image(systemName: selectedQuality == .uhd4k ? "sparkles.tv.fill" : "plus.circle.fill")
                        Text("Solicitar película en \(selectedQuality.shortLabel)")
                    }
                }
                .font(.system(.headline, design: .rounded).weight(.semibold))
                .foregroundStyle(.white)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 15)
                .liquidGlassCapsule(tint: ctaTint, interactive: true)
            }
            .buttonStyle(AppleScaleButtonStyle())
            .shadow(color: ctaTint.opacity(0.32), radius: 14, y: 6)
            .disabled(isSubmitting)
        } else {
            let isAvail = detail.availability == .available
            let text = isAvail ? "Disponible en tu servidor Jellyfin" : "Película ya solicitada o en proceso"
            Label(text, systemImage: isAvail ? "checkmark.circle.fill" : "clock.fill")
                .font(.system(.subheadline, design: .rounded).weight(.semibold))
                .foregroundStyle(isAvail ? AppleTheme.green : AppleTheme.orange)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 13.5)
                .liquidGlassCapsule(tint: isAvail ? AppleTheme.green : AppleTheme.orange)
        }
    }

    @ViewBuilder
    private func tvDockAction(_ detail: MediaDetailResponse) -> some View {
        let requestableSeasons = detail.seasons.filter(\.requestable)
        if !requestableSeasons.isEmpty {
            let disabled = selectedSeasons.isEmpty || isSubmitting
            let ctaTint: Color = selectedQuality == .uhd4k ? AppleTheme.indigo : AppleTheme.blue
            Button {
                Haptics.medium()
                Task { await submitRequest(detail) }
            } label: {
                HStack(spacing: 8) {
                    if isSubmitting {
                        ProgressView().tint(.white)
                        Text("Enviando solicitud...")
                    } else if selectedSeasons.isEmpty {
                        Text("Selecciona al menos 1 temporada")
                    } else {
                        Image(systemName: selectedQuality == .uhd4k ? "sparkles.tv.fill" : "plus.circle.fill")
                        Text(
                            selectedSeasons.count == 1
                                ? "Solicitar 1 temp. en \(selectedQuality.shortLabel)"
                                : "Solicitar \(selectedSeasons.count) temp. en \(selectedQuality.shortLabel)"
                        )
                    }
                }
                .font(.system(.headline, design: .rounded).weight(.semibold))
                .foregroundStyle(disabled ? .white.opacity(0.55) : .white)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 15)
                .liquidGlassCapsule(tint: disabled ? nil : ctaTint, interactive: !disabled)
            }
            .buttonStyle(AppleScaleButtonStyle())
            .shadow(color: disabled ? .clear : ctaTint.opacity(0.32), radius: 14, y: 6)
            .disabled(disabled)
        } else {
            Label("Todas las temporadas disponibles o solicitadas", systemImage: "checkmark.circle.fill")
                .font(.system(.subheadline, design: .rounded).weight(.semibold))
                .foregroundStyle(AppleTheme.green)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 13.5)
                .liquidGlassCapsule(tint: AppleTheme.green)
        }
    }

    private func metadataSummary(_ detail: MediaDetailResponse) -> String {
        var parts: [String] = [detail.mediaType.displayLabel]
        if let year = detail.year { parts.append(year) }
        if detail.mediaType == .movie, let runtime = detail.runtime {
            if runtime >= 60 {
                let h = runtime / 60
                let m = runtime % 60
                parts.append(m > 0 ? "\(h)h \(m)m" : "\(h)h")
            } else {
                parts.append("\(runtime) min")
            }
        } else if detail.mediaType == .tv, let seasons = detail.numberOfSeasons {
            parts.append(seasons == 1 ? "1 temporada" : "\(seasons) temporadas")
        }
        return parts.joined(separator: " · ")
    }

    private func seasonSubtitle(_ season: SeasonInfo) -> String {
        let epText = season.episodeCount > 0
            ? (season.episodeCount == 1 ? "1 episodio" : "\(season.episodeCount) episodios")
            : "Episodios por confirmar"
        if let air = season.airDate, air.count >= 4 {
            return "\(epText) · \(air.prefix(4))"
        }
        return epText
    }

    private func loadDetail() async {
        guard let client = settings.makeAPIClient() else {
            errorMessage = APIError.invalidServerURL.localizedDescription
            isLoading = false
            return
        }

        isLoading = true
        errorMessage = nil

        do {
            let loaded = try await client.getMediaDetail(type: mediaType, id: mediaId)
            detail = loaded
            if loaded.mediaType == .tv {
                selectedSeasons = Set(loaded.seasons.filter(\.requestable).map(\.seasonNumber))
            }
        } catch {
            errorMessage = error.localizedDescription
        }

        isLoading = false
    }

    private func submitRequest(_ detail: MediaDetailResponse) async {
        guard let client = settings.makeAPIClient() else {
            toast.show(APIError.invalidServerURL.localizedDescription, style: .error)
            return
        }

        let seasonsArg: [Int]? = detail.mediaType == .tv ? selectedSeasons.sorted() : nil
        if detail.mediaType == .tv && (seasonsArg?.isEmpty ?? true) {
            toast.show("Selecciona al menos una temporada.", style: .warning)
            return
        }

        isSubmitting = true
        actionErrorMessage = nil
        defer { isSubmitting = false }

        let payload = MediaRequestPayload(
            mediaType: detail.mediaType,
            mediaId: detail.mediaId,
            seasons: seasonsArg,
            is4k: selectedQuality.is4k,
            quality: selectedQuality
        )

        do {
            let response = try await client.requestMedia(payload)
            toast.show(response.message, style: .success)
            onRequested()
            await loadDetail()
        } catch {
            actionErrorMessage = error.localizedDescription
            toast.show(error.localizedDescription, style: .error, duration: .seconds(5))
        }
    }

    private func triggerManualSearch(_ detail: MediaDetailResponse) async {
        guard let client = settings.makeAPIClient() else {
            toast.show(APIError.invalidServerURL.localizedDescription, style: .error)
            return
        }

        isSearchingArr = true
        defer { isSearchingArr = false }

        do {
            let response = try await client.triggerMediaSearch(type: detail.mediaType, id: detail.mediaId)
            toast.show(response.message, style: .success, duration: .seconds(4))
            onRequested()
        } catch {
            toast.show(error.localizedDescription, style: .error)
        }
    }

    private func forceManualImport(_ detail: MediaDetailResponse) async {
        guard let client = settings.makeAPIClient() else {
            toast.show(APIError.invalidServerURL.localizedDescription, style: .error)
            return
        }

        isForcingImport = true
        defer { isForcingImport = false }

        do {
            let response = try await client.forceImportMedia(type: detail.mediaType, id: detail.mediaId)
            toast.show(response.message, style: .success, duration: .seconds(4))
            onRequested()
            try? await Task.sleep(for: .seconds(1))
            await loadDetail()
        } catch {
            toast.show(error.localizedDescription, style: .error, duration: .seconds(5))
        }
    }

    private func deleteMediaFromServer(_ detail: MediaDetailResponse) async {
        guard let client = settings.makeAPIClient() else {
            toast.show(APIError.invalidServerURL.localizedDescription, style: .error)
            return
        }

        isDeletingMedia = true
        defer { isDeletingMedia = false }

        do {
            let response = try await client.deleteMedia(
                type: detail.mediaType,
                id: detail.mediaId,
                deleteFiles: true
            )
            toast.show(response.message, style: .success, duration: .seconds(4))
            onRequested()
            await loadDetail()
        } catch {
            toast.show(error.localizedDescription, style: .error)
        }
    }
}
