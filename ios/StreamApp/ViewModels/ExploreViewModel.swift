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
    @Published var hideAvailable: Bool = false
    @Published var items: [MediaSearchItem] = []
    @Published var isLoading: Bool = false
    @Published var isLoadingMore: Bool = false
    @Published var currentPage: Int = 1
    @Published var totalPages: Int = 1
    @Published var errorMessage: String?

    private var searchTask: Task<Void, Never>?

    var hasMorePages: Bool {
        currentPage < totalPages && !isLoading
    }

    var filteredItems: [MediaSearchItem] {
        items.filter { item in
            let matchesType: Bool
            switch selectedFilter {
            case .all: matchesType = true
            case .movie: matchesType = item.mediaType == .movie
            case .tv: matchesType = item.mediaType == .tv
            }
            if !matchesType { return false }
            if hideAvailable && item.availability == .available { return false }
            return true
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
            currentPage = response.page
            totalPages = max(1, response.totalPages)
        } catch is CancellationError {
            return
        } catch {
            errorMessage = error.localizedDescription
        }

        isLoading = false
    }

    func loadNextPage(client: APIClient?) async {
        guard hasMorePages, !isLoadingMore, let client else { return }

        isLoadingMore = true
        defer { isLoadingMore = false }

        let nextPage = currentPage + 1
        let trimmed = searchQuery.trimmingCharacters(in: .whitespacesAndNewlines)

        do {
            let response: SearchResponse
            if trimmed.isEmpty {
                response = try await client.discoverTrending(page: nextPage)
            } else {
                response = try await client.searchMedia(query: trimmed, page: nextPage)
            }

            let existingIDs = Set(items.map(\.id))
            let newItems = response.results.filter { !existingIDs.contains($0.id) }
            items.append(contentsOf: newItems)
            currentPage = response.page
            totalPages = max(currentPage, response.totalPages)
        } catch is CancellationError {
            return
        } catch {
            // Fallo silencioso en paginación para no reemplazar los resultados ya cargados
        }
    }

    func quickRequestMovie(
        item: MediaSearchItem,
        quality: RequestQuality = .hd,
        client: APIClient?,
        toast: ToastManager
    ) async -> Bool {
        guard item.mediaType == .movie else { return false }
        guard let client else {
            toast.show(APIError.invalidServerURL.localizedDescription, style: .error)
            return false
        }

        let payload = MediaRequestPayload(
            mediaType: .movie,
            mediaId: item.mediaId,
            seasons: nil,
            is4k: quality.is4k,
            quality: quality
        )

        do {
            let response = try await client.requestMedia(payload)
            toast.show(response.message, style: .success)
            await fetchContent(client: client)
            return true
        } catch {
            toast.show(error.localizedDescription, style: .error)
            return false
        }
    }
}
