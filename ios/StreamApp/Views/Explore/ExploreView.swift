import SwiftUI
#if canImport(UIKit)
import UIKit
#endif

struct ExploreView: View {
    @Environment(\.horizontalSizeClass) private var horizontalSizeClass
    @EnvironmentObject private var settings: AppSettings
    @EnvironmentObject private var exploreVM: ExploreViewModel
    @EnvironmentObject private var requestsVM: RequestsViewModel
    @EnvironmentObject private var downloadsVM: DownloadsViewModel
    @EnvironmentObject private var toast: ToastManager

    @State private var selectedItem: MediaSearchItem?

    /// 2 columnas flexibles exactas en cualquier iPhone (SE 375pt → Pro Max 440pt); adaptativo en iPad.
    private var columns: [GridItem] {
        if horizontalSizeClass == .regular {
            return [GridItem(.adaptive(minimum: 165), spacing: 16)]
        }
        return [
            GridItem(.flexible(), spacing: 12),
            GridItem(.flexible(), spacing: 12),
        ]
    }

    private var showHeroSpotlight: Bool {
        exploreVM.searchQuery.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            && exploreVM.selectedFilter == .all
            && !exploreVM.filteredItems.isEmpty
    }

    private var gridItems: [MediaSearchItem] {
        showHeroSpotlight ? Array(exploreVM.filteredItems.dropFirst()) : exploreVM.filteredItems
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    // Filtros segmentados nativos
                    Picker("Tipo", selection: $exploreVM.selectedFilter) {
                        ForEach(MediaFilter.allCases) { filter in
                            Text(filter.rawValue).tag(filter)
                        }
                    }
                    .pickerStyle(.segmented)
                    .onChange(of: exploreVM.selectedFilter) { _, _ in
                        Haptics.selection()
                    }

                    // Banner de error de conectividad
                    if let error = exploreVM.errorMessage {
                        errorBanner(error)
                    }

                    if exploreVM.isLoading && exploreVM.items.isEmpty {
                        loadingSkeletons
                    } else if exploreVM.filteredItems.isEmpty && exploreVM.errorMessage == nil {
                        ContentUnavailableView(
                            exploreVM.searchQuery.isEmpty ? "Sin contenido" : "Sin resultados",
                            systemImage: "magnifyingglass",
                            description: Text(
                                exploreVM.searchQuery.isEmpty
                                    ? "Escribe el título de una película o serie para buscar en Seerr."
                                    : "Prueba con el título original o cambia el filtro de Películas / Series."
                            )
                        )
                        .padding(.top, 42)
                    } else {
                        // Hero Spotlight estilo Apple TV+ (ancho estrictamente acotado a la pantalla)
                        if showHeroSpotlight, let hero = exploreVM.filteredItems.first {
                            Button {
                                Haptics.light()
                                selectedItem = hero
                            } label: {
                                heroSpotlightCard(hero)
                            }
                            .buttonStyle(AppleScaleButtonStyle(pressedScale: 0.975))
                            .contextMenu {
                                mediaContextMenu(for: hero)
                            }
                        }

                        // Cabecera, filtro rápido de disponibilidad y cuadrícula de resultados
                        if !gridItems.isEmpty {
                            HStack(alignment: .center, spacing: 8) {
                                Text(showHeroSpotlight ? "Más en tendencias" : exploreVM.sectionTitle)
                                    .appleSectionHeader()
                                    .lineLimit(1)

                                Spacer(minLength: 6)

                                Button {
                                    Haptics.selection()
                                    withAnimation(.easeInOut(duration: 0.18)) {
                                        exploreVM.hideAvailable.toggle()
                                    }
                                } label: {
                                    HStack(spacing: 4) {
                                        Image(systemName: exploreVM.hideAvailable ? "eye.slash.fill" : "line.3.horizontal.decrease.circle")
                                            .font(.system(size: 10.5, weight: .semibold))
                                        Text(exploreVM.hideAvailable ? "Sin pedir" : "\(exploreVM.filteredItems.count) títulos")
                                            .font(.system(size: 11, weight: .semibold, design: .rounded))
                                    }
                                    .foregroundStyle(exploreVM.hideAvailable ? .white : .secondary)
                                    .padding(.horizontal, 9)
                                    .padding(.vertical, 4.5)
                                    .background(
                                        exploreVM.hideAvailable ? AppleTheme.blue : AppleTheme.surface,
                                        in: Capsule()
                                    )
                                    .overlay(
                                        Capsule().strokeBorder(
                                            exploreVM.hideAvailable ? Color.clear : Color.white.opacity(0.10),
                                            lineWidth: 0.6
                                        )
                                    )
                                }
                                .buttonStyle(AppleScaleButtonStyle(pressedScale: 0.94))
                            }
                            .padding(.top, 2)

                            LazyVGrid(columns: columns, spacing: 12) {
                                ForEach(gridItems) { item in
                                    Button {
                                        Haptics.light()
                                        selectedItem = item
                                    } label: {
                                        MediaCardView(item: item)
                                    }
                                    .buttonStyle(AppleScaleButtonStyle())
                                    .contextMenu {
                                        mediaContextMenu(for: item)
                                    }
                                }
                            }

                            // Paginación ("Cargar más")
                            if exploreVM.hasMorePages {
                                Button {
                                    Haptics.light()
                                    Task { await exploreVM.loadNextPage(client: settings.makeAPIClient()) }
                                } label: {
                                    HStack(spacing: 8) {
                                        if exploreVM.isLoadingMore {
                                            ProgressView().tint(.white)
                                            Text("Cargando más...")
                                        } else {
                                            Image(systemName: "plus.circle")
                                            Text("Cargar más resultados")
                                        }
                                    }
                                    .font(.system(.subheadline, design: .rounded).weight(.semibold))
                                    .foregroundStyle(.white.opacity(0.92))
                                    .frame(maxWidth: .infinity)
                                    .padding(.vertical, 12)
                                    .appleCard(cornerRadius: 16)
                                }
                                .buttonStyle(AppleScaleButtonStyle())
                                .disabled(exploreVM.isLoadingMore)
                                .padding(.top, 6)
                            }
                        }
                    }
                }
                .padding(.horizontal, 16)
                .padding(.top, 6)
                .padding(.bottom, 28)
            }
            .background(AppleTheme.ambientBackdrop(tint: AppleTheme.blue))
            .navigationTitle("Explorar")
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    ProfileQuickSwitchButton()
                }
            }
            .searchable(
                text: $exploreVM.searchQuery,
                placement: .navigationBarDrawer(displayMode: .always),
                prompt: "Películas o series en Seerr..."
            )
            .onChange(of: exploreVM.searchQuery) { _, _ in
                exploreVM.onSearchQueryChanged(client: settings.makeAPIClient())
            }
            .refreshable {
                Haptics.light()
                await exploreVM.fetchContent(client: settings.makeAPIClient())
            }
            .task {
                if exploreVM.items.isEmpty {
                    await exploreVM.fetchContent(client: settings.makeAPIClient())
                }
            }
            .sheet(item: $selectedItem) { item in
                MediaDetailSheet(
                    mediaType: item.mediaType,
                    mediaId: item.mediaId,
                    previewTitle: item.title,
                    onRequested: {
                        Task {
                            let client = settings.makeAPIClient()
                            await exploreVM.fetchContent(client: client)
                            await requestsVM.refresh(client: client, showLoader: false)
                            await downloadsVM.refresh(
                                client: client,
                                includeSeeding: settings.includeSeeding
                            )
                        }
                    }
                )
                .environmentObject(settings)
                .environmentObject(toast)
            }
        }
    }

    @ViewBuilder
    private func heroSpotlightCard(_ item: MediaSearchItem) -> some View {
        // Color.clear.frame(height: 220) bloquea el ancho al 100% del contenedor sin desbordarse nunca
        Color.clear
            .frame(height: 220)
            .overlay {
                ZStack {
                    LinearGradient(
                        colors: [AppleTheme.indigo.opacity(0.45), Color(white: 0.10), .black],
                        startPoint: .topLeading,
                        endPoint: .bottomTrailing
                    )
                    if let bg = item.backdropUrl ?? item.posterUrl, let url = URL(string: bg) {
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
                        .init(color: .black.opacity(0.22), location: 0.0),
                        .init(color: .black.opacity(0.45), location: 0.45),
                        .init(color: .black.opacity(0.94), location: 1.0),
                    ],
                    startPoint: .top,
                    endPoint: .bottom
                )
            }
            .overlay(alignment: .bottomLeading) {
                VStack(alignment: .leading, spacing: 7) {
                    HStack(spacing: 6) {
                        Text("DESTACADO")
                            .font(.system(size: 10, weight: .bold, design: .rounded))
                            .tracking(0.8)
                            .foregroundStyle(.white)
                            .padding(.horizontal, 8)
                            .padding(.vertical, 3.5)
                            .background(Color(red: 0.09, green: 0.09, blue: 0.11).opacity(0.84), in: Capsule())
                            .overlay(Capsule().strokeBorder(Color.white.opacity(0.16), lineWidth: 0.6))

                        MediaStatusPill(
                            availability: item.availability,
                            label: item.availabilityLabel
                        )

                        Spacer(minLength: 4)

                        if let rating = item.rating {
                            HStack(spacing: 3) {
                                Image(systemName: "star.fill")
                                    .font(.system(size: 10, weight: .bold))
                                    .foregroundStyle(.yellow)
                                Text(String(format: "%.1f", rating))
                                    .font(.system(size: 11, weight: .bold, design: .rounded))
                                    .monospacedDigit()
                                    .foregroundStyle(.white)
                            }
                            .padding(.horizontal, 8)
                            .padding(.vertical, 3.5)
                            .background(Color(red: 0.09, green: 0.09, blue: 0.11).opacity(0.84), in: Capsule())
                            .overlay(Capsule().strokeBorder(Color.white.opacity(0.16), lineWidth: 0.6))
                        }
                    }

                    Spacer(minLength: 0)

                    Text(item.title)
                        .font(.system(.title3, design: .default).weight(.bold))
                        .foregroundStyle(.white)
                        .lineLimit(2)

                    if !item.overview.isEmpty {
                        Text(item.overview)
                            .font(.caption)
                            .foregroundStyle(.white.opacity(0.76))
                            .lineLimit(2)
                    }

                    HStack(spacing: 8) {
                        Text([item.mediaType.displayLabel, item.year].compactMap { $0 }.joined(separator: " · "))
                            .font(.system(.caption, design: .rounded).weight(.medium))
                            .foregroundStyle(.white.opacity(0.72))

                        Spacer(minLength: 6)

                        HStack(spacing: 4) {
                            Image(systemName: item.availability == .unavailable ? "plus.circle.fill" : "info.circle.fill")
                            Text(item.availability == .unavailable ? "Solicitar" : "Ver detalle")
                        }
                        .font(.system(.caption, design: .rounded).weight(.semibold))
                        .foregroundStyle(.white)
                        .padding(.horizontal, 12)
                        .padding(.vertical, 6)
                        .background(
                            item.availability == .unavailable
                                ? AppleTheme.blue
                                : Color(red: 0.14, green: 0.14, blue: 0.17).opacity(0.90),
                            in: Capsule()
                        )
                    }
                    .padding(.top, 2)
                }
                .padding(14)
            }
            .clipShape(RoundedRectangle(cornerRadius: 22, style: .continuous))
            .overlay(
                RoundedRectangle(cornerRadius: 22, style: .continuous)
                    .strokeBorder(AppleTheme.specularBorder, lineWidth: 0.85)
            )
            .shadow(color: .black.opacity(0.48), radius: 16, y: 8)
    }

    @ViewBuilder
    private func mediaContextMenu(for item: MediaSearchItem) -> some View {
        Button {
            selectedItem = item
        } label: {
            Label("Ver detalle", systemImage: "info.circle")
        }

        if item.mediaType == .movie && item.availability == .unavailable {
            Button {
                Haptics.medium()
                Task {
                    let ok = await exploreVM.quickRequestMovie(
                        item: item,
                        quality: .hd,
                        client: settings.makeAPIClient(),
                        toast: toast
                    )
                    if ok {
                        let client = settings.makeAPIClient()
                        await requestsVM.refresh(client: client, showLoader: false)
                        await downloadsVM.refresh(
                            client: client,
                            includeSeeding: settings.includeSeeding
                        )
                    }
                }
            } label: {
                Label("Solicitar en HD (1080p)", systemImage: "tv")
            }

            Button {
                Haptics.medium()
                Task {
                    let ok = await exploreVM.quickRequestMovie(
                        item: item,
                        quality: .uhd4k,
                        client: settings.makeAPIClient(),
                        toast: toast
                    )
                    if ok {
                        let client = settings.makeAPIClient()
                        await requestsVM.refresh(client: client, showLoader: false)
                        await downloadsVM.refresh(
                            client: client,
                            includeSeeding: settings.includeSeeding
                        )
                    }
                }
            } label: {
                Label("Solicitar en 4K (2160p)", systemImage: "sparkles.tv")
            }
        }

        Button {
            #if canImport(UIKit)
            UIPasteboard.general.string = item.title
            #endif
            toast.show("Título copiado al portapapeles.", style: .info, duration: .seconds(2))
        } label: {
            Label("Copiar título", systemImage: "doc.on.doc")
        }
    }

    private func errorBanner(_ error: String) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Label("No se pudo consultar Seerr", systemImage: "exclamationmark.triangle.fill")
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(AppleTheme.red)
            Text(error)
                .font(.caption)
                .foregroundStyle(.secondary)
            Button("Reintentar") {
                Haptics.light()
                Task { await exploreVM.fetchContent(client: settings.makeAPIClient()) }
            }
            .buttonStyle(.bordered)
            .controlSize(.small)
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .appleCard(cornerRadius: 18, borderTint: AppleTheme.red)
    }

    private var loadingSkeletons: some View {
        VStack(spacing: 14) {
            RoundedRectangle(cornerRadius: 22, style: .continuous)
                .fill(AppleTheme.surface)
                .frame(height: 220)
                .redacted(reason: .placeholder)

            LazyVGrid(columns: columns, spacing: 12) {
                ForEach(0..<4, id: \.self) { _ in
                    RoundedRectangle(cornerRadius: 18, style: .continuous)
                        .fill(AppleTheme.surface)
                        .aspectRatio(2.0 / 3.4, contentMode: .fit)
                        .redacted(reason: .placeholder)
                }
            }
        }
    }
}
