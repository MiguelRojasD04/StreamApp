import SwiftUI
#if canImport(UIKit)
import UIKit
#endif

struct RequestsView: View {
    @EnvironmentObject private var settings: AppSettings
    @EnvironmentObject private var requestsVM: RequestsViewModel
    @EnvironmentObject private var exploreVM: ExploreViewModel
    @EnvironmentObject private var downloadsVM: DownloadsViewModel
    @EnvironmentObject private var toast: ToastManager

    @State private var selectedRequest: UserRequestItem?
    @State private var requestPendingCancel: UserRequestItem?

    var body: some View {
        NavigationStack {
            List {
                // Cabecera resumen + filtros
                Section {
                    summaryStrip
                        .listRowInsets(EdgeInsets(top: 6, leading: 16, bottom: 10, trailing: 16))
                        .listRowBackground(Color.clear)
                        .listRowSeparator(.hidden)

                    Picker("Estado", selection: $requestsVM.selectedFilter) {
                        ForEach(RequestFilter.allCases) { filter in
                            Text(filter.rawValue).tag(filter)
                        }
                    }
                    .pickerStyle(.segmented)
                    .onChange(of: requestsVM.selectedFilter) { _, _ in
                        Haptics.selection()
                    }
                    .listRowInsets(EdgeInsets(top: 0, leading: 16, bottom: 8, trailing: 16))
                    .listRowBackground(Color.clear)
                    .listRowSeparator(.hidden)

                    if let error = requestsVM.errorMessage {
                        VStack(alignment: .leading, spacing: 8) {
                            Label("No se pudieron cargar tus solicitudes", systemImage: "exclamationmark.triangle.fill")
                                .font(.subheadline.weight(.semibold))
                                .foregroundStyle(AppleTheme.red)
                            Text(error)
                                .font(.caption)
                                .foregroundStyle(.secondary)
                            Button("Reintentar") {
                                Haptics.light()
                                Task { await requestsVM.refresh(client: settings.makeAPIClient(), showLoader: true) }
                            }
                            .buttonStyle(.bordered)
                            .controlSize(.small)
                        }
                        .padding(14)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .appleCard(cornerRadius: 18, borderTint: AppleTheme.red)
                        .listRowInsets(EdgeInsets(top: 4, leading: 16, bottom: 8, trailing: 16))
                        .listRowBackground(Color.clear)
                        .listRowSeparator(.hidden)
                    }
                }

                // Listado de solicitudes o estado vacío
                if requestsVM.isLoading && requestsVM.items.isEmpty {
                    Section {
                        ForEach(0..<4, id: \.self) { _ in
                            RoundedRectangle(cornerRadius: 20, style: .continuous)
                                .fill(AppleTheme.surface)
                                .frame(height: 112)
                                .redacted(reason: .placeholder)
                                .listRowInsets(EdgeInsets(top: 6, leading: 16, bottom: 6, trailing: 16))
                                .listRowBackground(Color.clear)
                                .listRowSeparator(.hidden)
                        }
                    }
                } else if requestsVM.filteredItems.isEmpty && requestsVM.errorMessage == nil {
                    Section {
                        emptyRequestsView
                            .listRowInsets(EdgeInsets(top: 32, leading: 24, bottom: 24, trailing: 24))
                            .listRowBackground(Color.clear)
                            .listRowSeparator(.hidden)
                    }
                } else {
                    Section {
                        ForEach(requestsVM.filteredItems) { item in
                            Button {
                                Haptics.light()
                                selectedRequest = item
                            } label: {
                                RequestCardView(item: item)
                            }
                            .buttonStyle(AppleScaleButtonStyle())
                            .listRowInsets(EdgeInsets(top: 5, leading: 16, bottom: 5, trailing: 16))
                            .listRowBackground(Color.clear)
                            .listRowSeparator(.hidden)
                            .swipeActions(edge: .trailing, allowsFullSwipe: false) {
                                Button(role: .destructive) {
                                    Haptics.medium()
                                    requestPendingCancel = item
                                } label: {
                                    Label("Quitar pedido", systemImage: "xmark.circle")
                                }
                            }
                            .contextMenu {
                                Button {
                                    selectedRequest = item
                                } label: {
                                    Label("Ver detalle y gestionar", systemImage: "info.circle")
                                }

                                Button {
                                    #if canImport(UIKit)
                                    UIPasteboard.general.string = item.title
                                    #endif
                                    toast.show("Título copiado al portapapeles.", style: .info, duration: .seconds(2))
                                } label: {
                                    Label("Copiar título", systemImage: "doc.on.doc")
                                }

                                Button(role: .destructive) {
                                    Haptics.warning()
                                    requestPendingCancel = item
                                } label: {
                                    Label("Cancelar solicitud en Seerr", systemImage: "trash")
                                }
                            }
                        }
                    }
                }
            }
            .listStyle(.plain)
            .scrollContentBackground(.hidden)
            .background(AppleTheme.ambientBackdrop(tint: AppleTheme.indigo))
            .navigationTitle("Solicitudes")
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    ProfileQuickSwitchButton()
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button {
                        Haptics.light()
                        Task { await requestsVM.refresh(client: settings.makeAPIClient(), showLoader: false) }
                    } label: {
                        Image(systemName: "arrow.clockwise")
                            .font(.system(size: 14, weight: .semibold))
                    }
                }
            }
            .refreshable {
                Haptics.light()
                await requestsVM.refresh(client: settings.makeAPIClient(), showLoader: false)
            }
            .task {
                await requestsVM.refresh(client: settings.makeAPIClient(), showLoader: requestsVM.items.isEmpty)
            }
            .sheet(item: $selectedRequest) { item in
                MediaDetailSheet(
                    mediaType: item.mediaType,
                    mediaId: item.mediaId,
                    previewTitle: item.title,
                    onRequested: {
                        Task {
                            let client = settings.makeAPIClient()
                            await requestsVM.refresh(client: client, showLoader: false)
                            await exploreVM.fetchContent(client: client)
                            await downloadsVM.refresh(client: client, includeSeeding: settings.includeSeeding)
                        }
                    }
                )
                .environmentObject(settings)
                .environmentObject(toast)
            }
            .confirmationDialog(
                "¿Qué quieres eliminar de «\(requestPendingCancel?.title ?? "esta solicitud")»?",
                isPresented: Binding(
                    get: { requestPendingCancel != nil },
                    set: { if !$0 { requestPendingCancel = nil } }
                ),
                titleVisibility: .visible
            ) {
                if let item = requestPendingCancel {
                    Button("Eliminar del servidor (archivos + qBittorrent)", role: .destructive) {
                        Haptics.warning()
                        Task {
                            let client = settings.makeAPIClient()
                            let ok = await requestsVM.deleteMediaCompletely(
                                item: item,
                                client: client,
                                toast: toast
                            )
                            if ok {
                                await exploreVM.fetchContent(client: client)
                                await downloadsVM.refresh(
                                    client: client,
                                    includeSeeding: settings.includeSeeding
                                )
                            }
                            requestPendingCancel = nil
                        }
                    }

                    Button("Cancelar solo el pedido en Seerr", role: .destructive) {
                        Haptics.medium()
                        Task {
                            await requestsVM.cancelRequest(
                                item: item,
                                client: settings.makeAPIClient(),
                                toast: toast
                            )
                            requestPendingCancel = nil
                        }
                    }
                }
                Button("Volver", role: .cancel) {
                    requestPendingCancel = nil
                }
            } message: {
                Text("«Eliminar del servidor» borra la serie/película de Radarr/Sonarr junto a sus archivos en disco, purga todos sus torrents y datos en qBittorrent y limpia Seerr.")
            }
        }
    }

    private var summaryStrip: some View {
        HStack(spacing: 10) {
            summaryTile(title: "Total", value: "\(requestsVM.summary.totalCount)", tint: .white)
            summaryTile(
                title: "En proceso",
                value: "\(requestsVM.summary.inProgressCount)",
                tint: requestsVM.summary.inProgressCount > 0 ? AppleTheme.orange : .white.opacity(0.75)
            )
            summaryTile(
                title: "Disponibles",
                value: "\(requestsVM.summary.availableCount)",
                tint: requestsVM.summary.availableCount > 0 ? AppleTheme.green : .white.opacity(0.75)
            )
        }
    }

    private func summaryTile(title: String, value: String, tint: Color) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(title)
                .font(.system(size: 10.5, weight: .semibold, design: .rounded))
                .foregroundStyle(.secondary)
            Text(value)
                .font(.system(.title3, design: .rounded).weight(.bold))
                .monospacedDigit()
                .foregroundStyle(tint)
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .appleCard(cornerRadius: 16)
    }

    private var emptyRequestsView: some View {
        VStack(spacing: 14) {
            ZStack {
                Circle()
                    .fill(AppleTheme.indigo.opacity(0.14))
                    .frame(width: 68, height: 68)
                    .overlay(
                        Circle().strokeBorder(AppleTheme.indigo.opacity(0.28), lineWidth: 0.8)
                    )
                Image(systemName: "tray.full.fill")
                    .font(.system(size: 28, weight: .semibold))
                    .foregroundStyle(AppleTheme.indigo)
            }

            VStack(spacing: 6) {
                Text(requestsVM.selectedFilter == .all ? "Sin solicitudes todavía" : "Nada en este filtro")
                    .font(.system(.headline, design: .default).weight(.bold))
                    .foregroundStyle(.white)
                Text(
                    requestsVM.selectedFilter == .all
                        ? "Las películas y series que pidas en Seerr aparecerán aquí con su estado actualizado."
                        : "Prueba a cambiar a «Todas» para ver el resto de tus solicitudes."
                )
                .font(.subheadline)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
                .lineSpacing(2)
            }

            if requestsVM.selectedFilter == .all {
                Button {
                    Haptics.selection()
                    toast.pendingNavigationTab = .explore
                } label: {
                    Label("Explorar catálogo", systemImage: "magnifyingglass")
                        .font(.system(.subheadline, design: .rounded).weight(.semibold))
                        .foregroundStyle(.white)
                        .padding(.horizontal, 18)
                        .padding(.vertical, 10)
                        .liquidGlassCapsule(tint: AppleTheme.blue, interactive: true)
                }
                .buttonStyle(AppleScaleButtonStyle(pressedScale: 0.95))
                .padding(.top, 4)
            }
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 28)
    }
}
