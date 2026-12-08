import SwiftUI

struct ExploreView: View {
    @EnvironmentObject private var settings: AppSettings
    @EnvironmentObject private var exploreVM: ExploreViewModel
    @EnvironmentObject private var downloadsVM: DownloadsViewModel
    @EnvironmentObject private var toast: ToastManager

    @State private var selectedItem: MediaSearchItem?

    private let columns = [
        GridItem(.adaptive(minimum: 155), spacing: 14)
    ]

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
                VStack(alignment: .leading, spacing: 18) {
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
                        // Hero Spotlight estilo Apple TV+ cuando estamos en Tendencias
                        if showHeroSpotlight, let hero = exploreVM.filteredItems.first {
                            Button {
                                Haptics.light()
                                selectedItem = hero
                            } label: {
                                heroSpotlightCard(hero)
                            }
                            .buttonStyle(AppleScaleButtonStyle(pressedScale: 0.975))
                        }

                        // Cabecera de cuadrícula
                        if !gridItems.isEmpty {
                            HStack(alignment: .firstTextBaseline) {
                                Text(showHeroSpotlight ? "Más en tendencias" : exploreVM.sectionTitle)
                                    .appleSectionHeader()
                                Spacer()
                                Text("\(exploreVM.filteredItems.count) títulos")
                                    .font(.system(.caption, design: .rounded).weight(.medium))
                                    .foregroundStyle(.tertiary)
                            }

                            LazyVGrid(columns: columns, spacing: 14) {
                                ForEach(gridItems) { item in
                                    Button {
                                        Haptics.light()
                                        selectedItem = item
                                    } label: {
                                        MediaCardView(item: item)
                                    }
                                    .buttonStyle(AppleScaleButtonStyle())
                                }
                            }
                        }
                    }
                }
                .padding(.horizontal, 16)
                .padding(.top, 8)
                .padding(.bottom, 24)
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
        ZStack(alignment: .bottomLeading) {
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
            .frame(height: 228)
            .clipped()

            LinearGradient(
                colors: [.black.opacity(0.15), .black.opacity(0.45), .black.opacity(0.94)],
                startPoint: .top,
                endPoint: .bottom
            )

            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 6) {
                    Text("DESTACADO")
                        .font(.system(size: 10, weight: .bold, design: .rounded))
                        .tracking(0.8)
                        .foregroundStyle(.white)
                        .padding(.horizontal, 8)
                        .padding(.vertical, 3.5)
                        .background(.ultraThinMaterial, in: Capsule())

                    MediaStatusPill(
                        availability: item.availability,
                        label: item.availabilityLabel
                    )

                    Spacer()

                    if let rating = item.rating {
                        HStack(spacing: 3) {
                            Image(systemName: "star.fill")
                                .font(.system(size: 10, weight: .bold))
                                .foregroundStyle(.yellow)
                            Text(String(format: "%.1f", rating))
                                .font(.system(size: 11.5, weight: .bold, design: .rounded))
                                .monospacedDigit()
                                .foregroundStyle(.white)
                        }
                        .padding(.horizontal, 8)
                        .padding(.vertical, 3.5)
                        .background(.ultraThinMaterial, in: Capsule())
                    }
                }

                Spacer()

                Text(item.title)
                    .font(.system(.title2, design: .default).weight(.bold))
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
                        .foregroundStyle(.white.opacity(0.68))

                    Spacer()

                    HStack(spacing: 4) {
                        Image(systemName: item.availability == .unavailable ? "plus.circle.fill" : "info.circle.fill")
                        Text(item.availability == .unavailable ? "Solicitar" : "Ver detalle")
                    }
                    .font(.system(.caption, design: .rounded).weight(.semibold))
                    .foregroundStyle(.white)
                    .padding(.horizontal, 12)
                    .padding(.vertical, 6)
                    .background(
                        item.availability == .unavailable ? AnyShapeStyle(AppleTheme.blue) : AnyShapeStyle(.ultraThinMaterial),
                        in: Capsule()
                    )
                }
            }
            .padding(16)
        }
        .frame(height: 228)
        .clipShape(RoundedRectangle(cornerRadius: 24, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 24, style: .continuous)
                .strokeBorder(AppleTheme.specularBorder, lineWidth: 0.85)
        )
        .shadow(color: .black.opacity(0.5), radius: 18, y: 10)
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
        VStack(spacing: 16) {
            RoundedRectangle(cornerRadius: 24, style: .continuous)
                .fill(AppleTheme.surface)
                .frame(height: 220)
                .redacted(reason: .placeholder)

            LazyVGrid(columns: columns, spacing: 14) {
                ForEach(0..<4, id: \.self) { _ in
                    RoundedRectangle(cornerRadius: 20, style: .continuous)
                        .fill(AppleTheme.surface)
                        .aspectRatio(2.0 / 3.4, contentMode: .fit)
                        .redacted(reason: .placeholder)
                }
            }
        }
    }
}
