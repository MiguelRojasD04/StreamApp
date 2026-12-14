import Foundation
import SwiftUI

@MainActor
final class DownloadsViewModel: ObservableObject {
    @Published var items: [DownloadItem] = []
    @Published var summary: DownloadsSummary = .empty
    @Published var serviceNotes: [ServiceStatusNote] = []
    @Published var isLoading: Bool = false
    @Published var isDeleting: Bool = false
    @Published var importingItemIDs: Set<String> = []
    @Published var errorMessage: String?
    @Published var lastUpdated: Date?
    @Published var expandedAlertIDs: Set<String> = []
    @Published var expandedSeriesGroupIDs: Set<String> = []
    @Published var pendingDeleteItem: DownloadItem?

    private var pollingTask: Task<Void, Never>?
    private var inFlight: Bool = false

    var failedServices: [ServiceStatusNote] {
        serviceNotes.filter { !$0.ok && $0.configured }
    }

    /// Agrupa capítulos independientes de una misma serie en Sonarr (>= 2 descargas) manteniendo el orden de prioridad.
    var displayEntries: [DownloadDisplayEntry] {
        var itemsBySeriesKey: [String: [DownloadItem]] = [:]
        for item in items {
            if let key = item.seriesGroupKey {
                itemsBySeriesKey[key, default: []].append(item)
            }
        }

        var emittedKeys: Set<String> = []
        var entries: [DownloadDisplayEntry] = []

        for item in items {
            if let key = item.seriesGroupKey,
               let groupItems = itemsBySeriesKey[key],
               groupItems.count >= 2 {
                if emittedKeys.contains(key) { continue }
                emittedKeys.insert(key)

                let sortedChildren = groupItems.sorted { lhs, rhs in
                    let ls = lhs.seasonNumber ?? Int.max
                    let rs = rhs.seasonNumber ?? Int.max
                    if ls != rs { return ls < rs }
                    let le = lhs.episodeNumber ?? Int.max
                    let re = rhs.episodeNumber ?? Int.max
                    if le != re { return le < re }
                    return lhs.title.localizedCaseInsensitiveCompare(rhs.title) == .orderedAscending
                }
                let seriesTitle = sortedChildren.compactMap(\.resolvedSeriesTitle).first ?? item.title
                let group = SeriesDownloadGroup(
                    id: key,
                    seriesTitle: seriesTitle,
                    items: sortedChildren
                )
                entries.append(.seriesGroup(group))
            } else {
                entries.append(.single(item))
            }
        }

        return entries
    }

    func toggleSeriesGroup(for id: String) {
        Haptics.selection()
        withAnimation(.spring(response: 0.32, dampingFraction: 0.84)) {
            if expandedSeriesGroupIDs.contains(id) {
                expandedSeriesGroupIDs.remove(id)
            } else {
                expandedSeriesGroupIDs.insert(id)
            }
        }
    }

    var overallProgress: Double? {
        let active = items.filter { $0.state != .seeding }
        guard !active.isEmpty else { return nil }
        let totalBytes = active.reduce(0) { $0 + $1.totalBytes }
        if totalBytes > 0 {
            let downloadedBytes = active.reduce(0) { $0 + $1.downloadedBytes }
            return min(100.0, max(0.0, (Double(downloadedBytes) / Double(totalBytes)) * 100.0))
        }
        let sum = active.reduce(0.0) { $0 + $1.progress }
        return sum / Double(active.count)
    }

    func toggleAlert(for id: String) {
        Haptics.selection()
        withAnimation(.easeInOut(duration: 0.2)) {
            if expandedAlertIDs.contains(id) {
                expandedAlertIDs.remove(id)
            } else {
                expandedAlertIDs.insert(id)
            }
        }
    }

    func refresh(
        client: APIClient?,
        includeSeeding: Bool,
        showLoader: Bool = false,
        updateTimestamp: Bool = true
    ) async {
        guard !inFlight else { return }
        guard let client else {
            let msg = APIError.invalidServerURL.localizedDescription
            if errorMessage != msg { errorMessage = msg }
            return
        }

        inFlight = true
        if showLoader && items.isEmpty {
            isLoading = true
        }

        defer {
            inFlight = false
            if isLoading { isLoading = false }
        }

        do {
            let response = try await client.getDownloads(includeSeeding: includeSeeding)
            let changed = items != response.items
                || summary != response.summary
                || serviceNotes != response.services

            if changed {
                withAnimation(.easeInOut(duration: 0.25)) {
                    items = response.items
                    summary = response.summary
                    serviceNotes = response.services
                }
            }
            if errorMessage != nil {
                errorMessage = nil
            }
            if updateTimestamp || changed {
                lastUpdated = Date()
            }
        } catch is CancellationError {
            return
        } catch {
            let msg = error.localizedDescription
            if errorMessage != msg {
                errorMessage = msg
            }
        }
    }

    func startPolling(
        clientProvider: @escaping @MainActor () -> APIClient?,
        includeSeedingProvider: @escaping @MainActor () -> Bool,
        isDownloadsTabActive: Bool
    ) {
        stopPolling()
        let interval: Duration = isDownloadsTabActive ? .seconds(3) : .seconds(15)

        pollingTask = Task { [weak self] in
            guard let self else { return }
            while !Task.isCancelled {
                await self.refresh(
                    client: clientProvider(),
                    includeSeeding: includeSeedingProvider(),
                    showLoader: false,
                    updateTimestamp: isDownloadsTabActive
                )
                try? await Task.sleep(for: interval)
            }
        }
    }

    func stopPolling() {
        pollingTask?.cancel()
        pollingTask = nil
    }

    func confirmDelete(
        item: DownloadItem,
        removeFromClient: Bool,
        blocklist: Bool,
        deleteMedia: Bool = false,
        client: APIClient?,
        includeSeeding: Bool,
        toast: ToastManager
    ) async -> Bool {
        guard let client else {
            toast.show(APIError.invalidServerURL.localizedDescription, style: .error)
            return false
        }

        isDeleting = true
        defer { isDeleting = false }

        do {
            let response = try await client.deleteDownload(
                source: item.source,
                itemId: item.itemId,
                removeFromClient: removeFromClient,
                blocklist: item.canBlocklist ? blocklist : false,
                deleteMedia: item.canBlocklist ? deleteMedia : false
            )
            toast.show(response.message, style: .success)
            await refresh(client: client, includeSeeding: includeSeeding, showLoader: false)
            return true
        } catch {
            toast.show(error.localizedDescription, style: .error)
            return false
        }
    }

    func forceImport(
        item: DownloadItem,
        client: APIClient?,
        includeSeeding: Bool,
        toast: ToastManager
    ) async {
        guard let client else {
            toast.show(APIError.invalidServerURL.localizedDescription, style: .error)
            return
        }
        guard !importingItemIDs.contains(item.id) else { return }

        importingItemIDs.insert(item.id)
        defer { importingItemIDs.remove(item.id) }

        do {
            let response = try await client.forceImportDownload(source: item.source, itemId: item.itemId)
            toast.show(response.message, style: .success, duration: .seconds(4))
            try? await Task.sleep(for: .milliseconds(800))
            await refresh(client: client, includeSeeding: includeSeeding, showLoader: false)
        } catch {
            toast.show(error.localizedDescription, style: .error, duration: .seconds(5))
        }
    }
}
