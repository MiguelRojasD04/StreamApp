import Foundation

enum APIError: LocalizedError, Sendable {
    case invalidServerURL
    case invalidResponse
    case unauthorized(String)
    case serverError(statusCode: Int, message: String)
    case decodingError(String)
    case networkError(String)

    var errorDescription: String? {
        switch self {
        case .invalidServerURL:
            return "La URL del perfil activo no es válida o está vacía. Revísala en Ajustes."
        case .invalidResponse:
            return "Respuesta inesperada del servidor."
        case .unauthorized(let detail):
            return "\(detail) Revisa el campo APP_TOKEN en Ajustes."
        case .serverError(_, let message):
            return message
        case .decodingError(let detail):
            return "Error interpretando datos del servidor: \(detail)"
        case .networkError(let detail):
            return "No se pudo conectar con el servidor: \(detail)"
        }
    }
}

private struct FastAPIErrorBody: Decodable {
    let detail: String?
    let message: String?
}

struct APIClient: Sendable {
    let baseURL: URL
    let appToken: String
    private let session: URLSession

    init(baseURL: URL, appToken: String = "") {
        self.baseURL = baseURL
        self.appToken = appToken.trimmingCharacters(in: .whitespacesAndNewlines)
        let config = URLSessionConfiguration.default
        config.timeoutIntervalForRequest = 12
        config.timeoutIntervalForResource = 20
        config.waitsForConnectivity = false
        self.session = URLSession(configuration: config)
    }

    private func makeURL(path: String, queryItems: [URLQueryItem] = []) throws -> URL {
        guard var components = URLComponents(url: baseURL, resolvingAgainstBaseURL: false) else {
            throw APIError.invalidServerURL
        }
        let basePath = components.path.hasSuffix("/") ? String(components.path.dropLast()) : components.path
        let cleanPath = path.hasPrefix("/") ? path : "/\(path)"
        components.path = basePath + cleanPath
        if !queryItems.isEmpty {
            components.queryItems = queryItems
        }
        guard let finalURL = components.url else {
            throw APIError.invalidServerURL
        }
        return finalURL
    }

    private func perform<T: Decodable>(
        method: String = "GET",
        path: String,
        queryItems: [URLQueryItem] = [],
        body: Data? = nil
    ) async throws -> T {
        let url = try makeURL(path: path, queryItems: queryItems)
        var request = URLRequest(url: url)
        request.httpMethod = method
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        if !appToken.isEmpty {
            request.setValue(appToken, forHTTPHeaderField: "X-App-Token")
        }
        if let body {
            request.httpBody = body
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }

        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await session.data(for: request)
        } catch let urlError as URLError where urlError.code == .cancelled {
            throw CancellationError()
        } catch {
            throw APIError.networkError(error.localizedDescription)
        }

        guard let http = response as? HTTPURLResponse else {
            throw APIError.invalidResponse
        }

        guard (200...299).contains(http.statusCode) else {
            let parsed = try? JSONDecoder().decode(FastAPIErrorBody.self, from: data)
            let msg = parsed?.detail ?? parsed?.message ?? "Error HTTP \(http.statusCode)"
            if http.statusCode == 401 {
                throw APIError.unauthorized(msg)
            }
            throw APIError.serverError(statusCode: http.statusCode, message: msg)
        }

        do {
            return try JSONDecoder().decode(T.self, from: data)
        } catch {
            throw APIError.decodingError(error.localizedDescription)
        }
    }

    // MARK: - Seerr / Media

    func searchMedia(query: String, page: Int = 1) async throws -> SearchResponse {
        try await perform(
            path: "/api/search",
            queryItems: [
                URLQueryItem(name: "query", value: query),
                URLQueryItem(name: "page", value: String(page)),
            ]
        )
    }

    func discoverTrending(page: Int = 1) async throws -> SearchResponse {
        try await perform(
            path: "/api/discover",
            queryItems: [URLQueryItem(name: "page", value: String(page))]
        )
    }

    func getMediaDetail(type: MediaType, id: Int) async throws -> MediaDetailResponse {
        try await perform(path: "/api/media/\(type.rawValue)/\(id)")
    }

    func requestMedia(_ payload: MediaRequestPayload) async throws -> MediaRequestResponse {
        let encoded = try JSONEncoder().encode(payload)
        return try await perform(method: "POST", path: "/api/request", body: encoded)
    }

    func deleteMedia(type: MediaType, id: Int, deleteFiles: Bool = true) async throws -> DeleteMediaResponse {
        try await perform(
            method: "DELETE",
            path: "/api/media/\(type.rawValue)/\(id)",
            queryItems: [
                URLQueryItem(name: "deleteFiles", value: deleteFiles ? "true" : "false")
            ]
        )
    }

    func triggerMediaSearch(type: MediaType, id: Int) async throws -> TriggerSearchResponse {
        try await perform(
            method: "POST",
            path: "/api/media/\(type.rawValue)/\(id)/search"
        )
    }

    func forceImportMedia(type: MediaType, id: Int) async throws -> ForceMediaImportResponse {
        try await perform(
            method: "POST",
            path: "/api/media/\(type.rawValue)/\(id)/import"
        )
    }

    func getRequests(take: Int = 50, skip: Int = 0) async throws -> RequestsResponse {
        try await perform(
            path: "/api/requests",
            queryItems: [
                URLQueryItem(name: "take", value: String(take)),
                URLQueryItem(name: "skip", value: String(skip)),
            ]
        )
    }

    func cancelRequest(requestId: Int) async throws -> CancelRequestResponse {
        try await perform(
            method: "DELETE",
            path: "/api/requests/\(requestId)"
        )
    }

    // MARK: - Downloads (Radarr + Sonarr + qBittorrent)

    func getDownloads(includeSeeding: Bool = false) async throws -> DownloadsResponse {
        try await perform(
            path: "/api/downloads",
            queryItems: [
                URLQueryItem(name: "include_seeding", value: includeSeeding ? "true" : "false")
            ]
        )
    }

    func deleteDownload(
        source: DownloadSource,
        itemId: String,
        removeFromClient: Bool,
        blocklist: Bool,
        deleteMedia: Bool = false
    ) async throws -> DeleteDownloadResponse {
        let encodedId = itemId.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? itemId
        return try await perform(
            method: "DELETE",
            path: "/api/downloads/\(source.rawValue)/\(encodedId)",
            queryItems: [
                URLQueryItem(name: "removeFromClient", value: removeFromClient ? "true" : "false"),
                URLQueryItem(name: "blocklist", value: blocklist ? "true" : "false"),
                URLQueryItem(name: "deleteMedia", value: deleteMedia ? "true" : "false"),
            ]
        )
    }

    func forceImportDownload(source: DownloadSource, itemId: String) async throws -> ForceImportResponse {
        let encodedId = itemId.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? itemId
        return try await perform(
            method: "POST",
            path: "/api/downloads/\(source.rawValue)/\(encodedId)/import"
        )
    }

    // MARK: - Health

    func getHealth() async throws -> HealthResponse {
        try await perform(path: "/api/health")
    }
}
