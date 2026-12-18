import SwiftUI
#if canImport(UIKit)
import UIKit
#endif

struct DownloadsView: View {
    @EnvironmentObject private var settings: AppSettings
    @EnvironmentObject private var exploreVM: ExploreViewModel
    @EnvironmentObject private var requestsVM: RequestsViewModel
    @EnvironmentObject private var downloadsVM: DownloadsViewModel
    @EnvironmentObject private var toast: ToastManager

    var body: some View {
        NavigationStack {
            List {
                // Cabecera Bento de telemetría con altura perfectamente alineada
                Section {
                    bentoTelemetryHeader
                        .listRowInsets(EdgeInsets(top: 6, leading: 16, bottom: 10, trailing: 16))
                        .listRowBackground(Color.clear)
                        .listRowSeparator(.hidden)

                    liveStatusBar
                        .listRowInsets(EdgeInsets(top: 0, leading: 16, bottom: 6, trailing: 16))
                        .listRowBackground(Color.clear)
                        .listRowSeparator(.hidden)

                    if !downloadsVM.failedServices.isEmpty {
                        degradedServicesBanner
                            .listRowInsets(EdgeInsets(top: 4, leading: 16, bottom: 8, trailing: 16))
                            .listRowBackground(Color.clear)
                            .listRowSeparator(.hidden)
                    }

                    if let error = downloadsVM.errorMessage {
                        HStack(spacing: 10) {
                            Image(systemName: "wifi.exclamationmark")
                                .foregroundStyle(AppleTheme.red)
                            Text(error)
                                .font(.caption)
                                .foregroundStyle(AppleTheme.red)
                        }
                        .padding(12)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .appleCard(cornerRadius: 16, borderTint: AppleTheme.red)
                        .listRowInsets(EdgeInsets(top: 4, leading: 16, bottom: 8, trailing: 16))
                        .listRowBackground(Color.clear)
                        .listRowSeparator(.hidden)
                    }
                }

                // Lista de descargas o estado vacío estilizado
                if downloadsVM.isLoading && downloadsVM.items.isEmpty {
                    Section {
                        ForEach(0..<3, id: \.self) { _ in
                            RoundedRectangle(cornerRadius: 22, style: .continuous)
                                .fill(AppleTheme.surface)
                                .frame(height: 158)
                                .redacted(reason: .placeholder)
                                .listRowInsets(EdgeInsets(top: 6, leading: 16, bottom: 6, trailing: 16))
                                .listRowBackground(Color.clear)
                                .listRowSeparator(.hidden)
                        }
                    }
                } else if downloadsVM.items.isEmpty {
                    Section {
                        emptyDownloadsView
                            .listRowInsets(EdgeInsets(top: 32, leading: 24, bottom: 24, trailing: 24))
                            .listRowBackground(Color.clear)
                            .listRowSeparator(.hidden)
                    }
                } else {
                    Section {
                        ForEach(downloadsVM.displayEntries) { entry in
                            switch entry {
                            case .seriesGroup(let group):
                                SeriesDownloadGroupCardView(
                                    group: group,
                                    isExpanded: downloadsVM.expandedSeriesGroupIDs.contains(group.id),
                                    expandedAlertIDs: downloadsVM.expandedAlertIDs,
                                    importingItemIDs: downloadsVM.importingItemIDs,
                                    onToggleExpand: { downloadsVM.toggleSeriesGroup(for: group.id) },
                                    onToggleAlert: { id in downloadsVM.toggleAlert(for: id) },
                                    onForceImportEpisode: { ep in
                                        Task {
                                            await downloadsVM.forceImport(
                                                item: ep,
                                                client: settings.makeAPIClient(),
                                                includeSeeding: settings.includeSeeding,
                                                toast: toast
                                            )
                                        }
                                    },
                                    onCancelEpisode: { ep in downloadsVM.pendingDeleteItem = ep },
                                    onCancelAll: { downloadsVM.pendingDeleteItem = group.asGroupDeleteItem }
                                )
                                .listRowInsets(EdgeInsets(top: 6, leading: 16, bottom: 6, trailing: 16))
                                .listRowBackground(Color.clear)
                                .listRowSeparator(.hidden)
                                .swipeActions(edge: .trailing, allowsFullSwipe: false) {
                                    Button(role: .destructive) {
                                        Haptics.medium()
                                        downloadsVM.pendingDeleteItem = group.asGroupDeleteItem
                                    } label: {
                                        Label("Cancelar todos", systemImage: "trash")
                                    }
                                }

                            case .single(let item):
                                DownloadCardView(
                                    item: item,
                                    isAlertExpanded: downloadsVM.expandedAlertIDs.contains(item.id),
                                    isForceImporting: downloadsVM.importingItemIDs.contains(item.id),
                                    onToggleAlert: { downloadsVM.toggleAlert(for: item.id) },
                                    onForceImportTap: {
                                        Task {
                                            await downloadsVM.forceImport(
                                                item: item,
                                                client: settings.makeAPIClient(),
                                                includeSeeding: settings.includeSeeding,
                                                toast: toast
                                            )
                                        }
                                    },
                                    onCancelTap: { downloadsVM.pendingDeleteItem = item }
                                )
                                .listRowInsets(EdgeInsets(top: 6, leading: 16, bottom: 6, trailing: 16))
                                .listRowBackground(Color.clear)
                                .listRowSeparator(.hidden)
                                .swipeActions(edge: .trailing, allowsFullSwipe: false) {
                                    Button(role: .destructive) {
                                        Haptics.medium()
                                        downloadsVM.pendingDeleteItem = item
                                    } label: {
                                        Label("Cancelar", systemImage: "trash")
                                    }
                                }
                                .contextMenu {
                                    if item.isForceImportAvailable {
                                        Button {
                                            Haptics.medium()
                                            Task {
                                                await downloadsVM.forceImport(
                                                    item: item,
                                                    client: settings.makeAPIClient(),
                                                    includeSeeding: settings.includeSeeding,
                                                    toast: toast
                                                )
                                            }
                                        } label: {
                                            Label("Forzar importación", systemImage: "square.and.arrow.down.on.square.fill")
                                        }
                                    }
                                    if let release = item.releaseName ?? item.subtitle {
                                        Button {
                                            #if canImport(UIKit)
                                            UIPasteboard.general.string = release
                                            #endif
                                            toast.show("Nombre del release copiado.", style: .info, duration: .seconds(2))
                                        } label: {
                                            Label("Copiar release", systemImage: "doc.on.doc")
                                        }
                                    }
                                    Button(role: .destructive) {
                                        Haptics.medium()
                                        downloadsVM.pendingDeleteItem = item
                                    } label: {
                                        Label("Cancelar / Borrar", systemImage: "trash")
                                    }
                                }
                            }
                        }
                    }
                }
            }
            .listStyle(.plain)
            .scrollContentBackground(.hidden)
            .background(AppleTheme.ambientBackdrop(tint: AppleTheme.cyan))
            .navigationTitle("Descargas")
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    ProfileQuickSwitchButton()
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button {
                        Haptics.light()
                        Task {
                            await downloadsVM.refresh(
                                client: settings.makeAPIClient(),
                                includeSeeding: settings.includeSeeding,
                                showLoader: false
                            )
                        }
                    } label: {
                        Image(systemName: "arrow.clockwise")
                            .font(.system(size: 14, weight: .semibold))
                    }
                }
            }
            .refreshable {
                Haptics.light()
                await downloadsVM.refresh(
                    client: settings.makeAPIClient(),
                    includeSeeding: settings.includeSeeding,
                    showLoader: false
                )
            }
            .sheet(item: $downloadsVM.pendingDeleteItem) { item in
                DeleteDownloadSheet(
                    item: item,
                    isDeleting: downloadsVM.isDeleting,
                    onConfirm: { removeFromClient, blocklist, deleteMedia in
                        let client = settings.makeAPIClient()
                        let ok = await downloadsVM.confirmDelete(
                            item: item,
                            removeFromClient: removeFromClient,
                            blocklist: blocklist,
                            deleteMedia: deleteMedia,
                            client: client,
                            includeSeeding: settings.includeSeeding,
                            toast: toast
                        )
                        if ok && deleteMedia {
                            await exploreVM.fetchContent(client: client)
                            await requestsVM.refresh(client: client, showLoader: false)
                        }
                        return ok
                    }
                )
            }
        }
    }

    private var bentoTelemetryHeader: some View {
        HStack(spacing: 12) {
            // Tarjeta principal igualada a la altura exacta de la columna derecha
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 5) {
                    Image(systemName: "arrow.down.circle.fill")
                        .font(.caption.weight(.bold))
                        .foregroundStyle(AppleTheme.cyan)
                    Text("VELOCIDAD EN VIVO")
                        .font(.system(size: 10, weight: .bold, design: .rounded))
                        .tracking(0.6)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }

                Spacer(minLength: 4)

                Text(downloadsVM.summary.totalSpeedHuman)
                    .font(.system(size: 30, weight: .bold, design: .rounded))
                    .monospacedDigit()
                    .foregroundStyle(
                        downloadsVM.summary.totalSpeedBps > 0
                            ? AnyShapeStyle(LinearGradient(colors: [.white, AppleTheme.cyan], startPoint: .leading, endPoint: .trailing))
                            : AnyShapeStyle(Color.white.opacity(0.85))
                    )
                    .lineLimit(1)
                    .minimumScaleFactor(0.72)

                Spacer(minLength: 4)

                if let overall = downloadsVM.overallProgress {
                    VStack(alignment: .leading, spacing: 5) {
                        GeometryReader { geo in
                            ZStack(alignment: .leading) {
                                Capsule().fill(Color.white.opacity(0.10))
                                Capsule()
                                    .fill(LinearGradient(colors: [AppleTheme.blue, AppleTheme.cyan], startPoint: .leading, endPoint: .trailing))
                                    .frame(width: max(0, geo.size.width * CGFloat(overall / 100.0)))
                                    .animation(.easeOut(duration: 0.45), value: overall)
                            }
                        }
                        .frame(height: 5)

                        Text(String(format: "Progreso global · %.0f%%", overall))
                            .font(.system(size: 11, weight: .medium, design: .rounded))
                            .monospacedDigit()
                            .foregroundStyle(.secondary)
                            .lineLimit(1)
                    }
                } else {
                    Text(downloadsVM.summary.totalSpeedBps > 0 ? "Descargando vía qBittorrent" : "En espera de transferencia")
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }
            }
            .padding(14)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
            .appleCard(cornerRadius: 22)

            // Columna derecha: Activas + Avisos
            VStack(spacing: 10) {
                miniStatTile(
                    label: "Activas",
                    value: "\(downloadsVM.summary.activeCount)",
                    tint: .white
                )
                miniStatTile(
                    label: "Avisos",
                    value: "\(downloadsVM.summary.warningsCount)",
                    tint: downloadsVM.summary.warningsCount > 0 ? AppleTheme.orange : .white.opacity(0.75)
                )
            }
            .frame(width: 96)
        }
        .fixedSize(horizontal: false, vertical: true)
    }

    private func miniStatTile(label: String, value: String, tint: Color) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(label)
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

    private var emptyDownloadsView: some View {
        VStack(spacing: 14) {
            ZStack {
                Circle()
                    .fill(AppleTheme.cyan.opacity(0.12))
                    .frame(width: 68, height: 68)
                    .overlay(
                        Circle().strokeBorder(AppleTheme.cyan.opacity(0.25), lineWidth: 0.8)
                    )
                Image(systemName: "arrow.down.circle.fill")
                    .font(.system(size: 30, weight: .semibold))
                    .foregroundStyle(AppleTheme.cyan)
            }

            VStack(spacing: 6) {
                Text("Sin descargas activas")
                    .font(.system(.headline, design: .default).weight(.bold))
                    .foregroundStyle(.white)
                Text("Cuando solicites una película o serie aparecerá aquí con su progreso en tiempo real.")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
                    .lineSpacing(2)
            }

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
        .frame(maxWidth: .infinity)
        .padding(.vertical, 28)
    }

    private var liveStatusBar: some View {
        HStack {
            HStack(spacing: 6) {
                Circle()
                    .fill(AppleTheme.green)
                    .frame(width: 7, height: 7)
                    .shadow(color: AppleTheme.green.opacity(0.7), radius: 4)
                if let updated = downloadsVM.lastUpdated {
                    Text("Actualizado \(updated.formatted(date: .omitted, time: .standard))")
                        .font(.system(.caption, design: .rounded))
                        .foregroundStyle(.secondary)
                        .monospacedDigit()
                } else {
                    Text("Actualización en vivo (3s)")
                        .font(.system(.caption, design: .rounded))
                        .foregroundStyle(.secondary)
                }
            }

            Spacer(minLength: 8)

            Button {
                Haptics.selection()
                settings.includeSeeding.toggle()
                Task {
                    await downloadsVM.refresh(
                        client: settings.makeAPIClient(),
                        includeSeeding: settings.includeSeeding
                    )
                }
            } label: {
                Text(settings.includeSeeding ? "Ocultar completados" : "Ver completados")
                    .font(.system(size: 11, weight: .semibold, design: .rounded))
                    .foregroundStyle(settings.includeSeeding ? .white : .secondary)
                    .padding(.horizontal, 11)
                    .padding(.vertical, 5.5)
                    .background(
                        settings.includeSeeding ? AppleTheme.blue : AppleTheme.surface,
                        in: Capsule()
                    )
                    .overlay(
                        Capsule()
                            .strokeBorder(
                                settings.includeSeeding ? Color.clear : Color.white.opacity(0.10),
                                lineWidth: 0.6
                            )
                    )
            }
            .buttonStyle(AppleScaleButtonStyle(pressedScale: 0.95))
        }
    }

    private var degradedServicesBanner: some View {
        VStack(alignment: .leading, spacing: 5) {
            ForEach(downloadsVM.failedServices) { svc in
                (Text("\(svc.service.displayName): ").bold() + Text(svc.error ?? "No disponible"))
                    .font(.caption)
                    .foregroundStyle(AppleTheme.orange)
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .appleCard(cornerRadius: 16, borderTint: AppleTheme.orange)
    }
}
