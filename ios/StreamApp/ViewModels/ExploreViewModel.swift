import Foundation
import SwiftUI

enum MediaFilter: String, CaseIterable, Identifiable {
    case all = "Todos"
    case movie = "Películas"
    case tv = "Series"

    var id: String { rawValue }
}

@MainActor
final class ExploreViewModel: ObservableObject {
    @Published var searchQuery: String = ""
    @Published var selectedFilter: MediaFilter = .all
    @Published var items: [MediaSearchItem] = []
    @Published var isLoading: Bool = false
    @Published var errorMessage: String?

    private var searchTask: Task<Void, Never>?

    var filteredItems: [MediaSearchItem] {
        switch selectedFilter {
        case .all:
            return items
        case .movie:
            return items.filter { $0.mediaType == .movie }
        case .tv:
            return items.filter { $0.mediaType == .tv }
        }
    }

    var sectionTitle: String {
        let trimmed = searchQuery.trimmingCharacters(in: .whitespacesAndNewlines)
        return trimmed.isEmpty ? "Tendencias ahora" : "Resultados para \"\(trimmed)\""
    }

    func onSearchQueryChanged(client: APIClient?) {
        searchTask?.cancel()
        searchTask = Task { [weak self] in
            guard let self else { return }
            let trimmed = self.searchQuery.trimmingCharacters(in: .whitespacesAndNewlines)
            if !trimmed.isEmpty {
                do {
                    try await Task.sleep(for: .milliseconds(400))
                } catch {
                    return
                }
            }
            guard !Task.isCancelled else { return }
            await self.fetchContent(client: client)
        }
    }

    func fetchContent(client: APIClient?) async {
        guard let client else {
            errorMessage = APIError.invalidServerURL.localizedDescription
            items = []
            return
        }

        isLoading = true
        errorMessage = nil

        let trimmed = searchQuery.trimmingCharacters(in: .whitespacesAndNewlines)

        do {
            let response: SearchResponse
            if trimmed.isEmpty {
                response = try await client.discoverTrending(page: 1)
            } else {
                response = try await client.searchMedia(query: trimmed, page: 1)
            }
            items = response.results
        } catch is CancellationError {
            return
        } catch {
            errorMessage = error.localizedDescription
        }

        isLoading = false
    }
}
