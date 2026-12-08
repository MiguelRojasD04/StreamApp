import Foundation
import SwiftUI

@MainActor
final class DownloadsViewModel: ObservableObject {
    @Published var items: [DownloadItem] = []
    @Published var summary: DownloadsSummary = .empty
    @Published var serviceNotes: [ServiceStatusNote] = []
    @Published var isLoading: Bool = false
    @Published var isDeleting: Bool = false
    @Published var errorMessage: String?
    @Published var lastUpdated: Date?
    @Published var expandedAlertIDs: Set<String> = []
    @Published var pendingDeleteItem: DownloadItem?

    private var pollingTask: Task<Void, Never>?
    private var inFlight: Bool = false

    var failedServices: [ServiceStatusNote] {
        serviceNotes.filter { !$0.ok && $0.configured }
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

    func refresh(client: APIClient?, includeSeeding: Bool, showLoader: Bool = false) async {
        guard !inFlight else { return }
        guard let client else {
            errorMessage = APIError.invalidServerURL.localizedDescription
            return
        }

        inFlight = true
        if showLoader && items.isEmpty {
            isLoading = true
        }

        defer {
            inFlight = false
            isLoading = false
        }

        do {
            let response = try await client.getDownloads(includeSeeding: includeSeeding)
            withAnimation(.easeInOut(duration: 0.25)) {
                items = response.items
                summary = response.summary
                serviceNotes = response.services
            }
            errorMessage = nil
            lastUpdated = Date()
        } catch is CancellationError {
            return
        } catch {
            errorMessage = error.localizedDescription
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
                    showLoader: false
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
                blocklist: item.canBlocklist ? blocklist : false
            )
            toast.show(response.message, style: .success)
            await refresh(client: client, includeSeeding: includeSeeding, showLoader: false)
            return true
        } catch {
            toast.show(error.localizedDescription, style: .error)
            return false
        }
    }
}
