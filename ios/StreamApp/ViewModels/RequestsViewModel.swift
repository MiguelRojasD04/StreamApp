import Foundation
import SwiftUI

enum RequestFilter: String, CaseIterable, Identifiable {
    case all = "Todas"
    case inProgress = "En proceso"
    case available = "Disponibles"

    var id: String { rawValue }
}

@MainActor
final class RequestsViewModel: ObservableObject {
    @Published var items: [UserRequestItem] = []
    @Published var summary: RequestsSummary = .empty
    @Published var selectedFilter: RequestFilter = .all
    @Published var isLoading: Bool = false
    @Published var errorMessage: String?

    var filteredItems: [UserRequestItem] {
        switch selectedFilter {
        case .all:
            return items
        case .inProgress:
            return items.filter { !$0.isAvailableOrPartial && !$0.isDeclinedOrFailed }
        case .available:
            return items.filter { $0.isAvailableOrPartial }
        }
    }

    func refresh(client: APIClient?, showLoader: Bool = false) async {
        guard let client else {
            errorMessage = APIError.invalidServerURL.localizedDescription
            items = []
            return
        }

        if showLoader && items.isEmpty {
            isLoading = true
        }
        errorMessage = nil

        do {
            let response = try await client.getRequests(take: 50, skip: 0)
            withAnimation(.easeInOut(duration: 0.22)) {
                items = response.items
                summary = response.summary
            }
        } catch is CancellationError {
            return
        } catch {
            errorMessage = error.localizedDescription
        }

        isLoading = false
    }

    func cancelRequest(
        item: UserRequestItem,
        client: APIClient?,
        toast: ToastManager
    ) async {
        guard let client else {
            toast.show(APIError.invalidServerURL.localizedDescription, style: .error)
            return
        }

        do {
            let response = try await client.cancelRequest(requestId: item.requestId)
            toast.show(response.message, style: .success)
            await refresh(client: client, showLoader: false)
        } catch {
            toast.show(error.localizedDescription, style: .error)
        }
    }

    func deleteMediaCompletely(
        item: UserRequestItem,
        client: APIClient?,
        toast: ToastManager
    ) async -> Bool {
        guard let client else {
            toast.show(APIError.invalidServerURL.localizedDescription, style: .error)
            return false
        }

        do {
            let response = try await client.deleteMedia(
                type: item.mediaType,
                id: item.mediaId,
                deleteFiles: true
            )
            toast.show(response.message, style: .success, duration: .seconds(4))
            await refresh(client: client, showLoader: false)
            return true
        } catch {
            toast.show(error.localizedDescription, style: .error, duration: .seconds(5))
            return false
        }
    }
}
