import Foundation

enum MediaType: String, Codable, Sendable, Hashable {
    case movie
    case tv

    var displayLabel: String {
        switch self {
        case .movie: return "Película"
        case .tv: return "Serie"
        }
    }

    var systemImage: String {
        switch self {
        case .movie: return "film"
        case .tv: return "tv"
        }
    }
}

enum RequestQuality: String, CaseIterable, Codable, Identifiable, Sendable, Hashable {
    case hd = "hd"
    case uhd4k = "4k"

    var id: String { rawValue }

    var shortLabel: String {
        switch self {
        case .hd: return "HD"
        case .uhd4k: return "4K"
        }
    }

    var titleLabel: String {
        switch self {
        case .hd: return "HD · 1080p"
        case .uhd4k: return "4K · 2160p"
        }
    }

    var subtitleLabel: String {
        switch self {
        case .hd: return "Descarga rápida · menor peso"
        case .uhd4k: return "Ultra HD · máxima calidad"
        }
    }

    var systemImage: String {
        switch self {
        case .hd: return "tv"
        case .uhd4k: return "sparkles.tv"
        }
    }

    var is4k: Bool {
        self == .uhd4k
    }
}

enum MediaAvailability: String, Codable, Sendable, Hashable {
    case available
    case partiallyAvailable = "partially_available"
    case processing
    case pending
    case unavailable

    init(from decoder: Decoder) throws {
        let container = try decoder.singleValueContainer()
        let raw = try container.decode(String.self)
        self = MediaAvailability(rawValue: raw) ?? .unavailable
    }
}

enum DiagnosticStage: String, Codable, Sendable, Hashable {
    case unreleased
    case downloading
    case stalled
    case importBlocked = "import_blocked"
    case missingRelease = "missing_release"
    case unmonitored
    case pendingApproval = "pending_approval"
    case waitingSync = "waiting_sync"
    case notInArr = "not_in_arr"
    case complete

    init(from decoder: Decoder) throws {
        let container = try decoder.singleValueContainer()
        let raw = try container.decode(String.self)
        self = DiagnosticStage(rawValue: raw) ?? .missingRelease
    }

    var systemImage: String {
        switch self {
        case .downloading: return "arrow.down.circle.fill"
        case .stalled: return "pause.circle.fill"
        case .importBlocked: return "exclamationmark.triangle.fill"
        case .missingRelease: return "magnifyingglass.circle.fill"
        case .unreleased: return "calendar.badge.clock"
        case .unmonitored: return "eye.slash.circle.fill"
        case .pendingApproval: return "clock.badge.questionmark"
        case .waitingSync: return "arrow.triangle.2.circlepath.circle.fill"
        case .notInArr: return "questionmark.folder.fill"
        case .complete: return "checkmark.circle.fill"
        }
    }
}

struct MediaDiagnostic: Codable, Sendable, Hashable {
    let stage: DiagnosticStage
    let headline: String
    let detail: String
    let missingEpisodes: [String]
    let missingEpisodesTotal: Int
    let downloadedEpisodesCount: Int
    let airedEpisodesCount: Int
    let upcomingEpisodesCount: Int
    let nextAirDate: String?
    let activeQueueCount: Int
    let queueWarnings: [String]
    let canTriggerSearch: Bool
    let canForceImport: Bool?

    enum CodingKeys: String, CodingKey {
        case stage
        case headline
        case detail
        case missingEpisodes = "missing_episodes"
        case missingEpisodesTotal = "missing_episodes_total"
        case downloadedEpisodesCount = "downloaded_episodes_count"
        case airedEpisodesCount = "aired_episodes_count"
        case upcomingEpisodesCount = "upcoming_episodes_count"
        case nextAirDate = "next_air_date"
        case activeQueueCount = "active_queue_count"
        case queueWarnings = "queue_warnings"
        case canTriggerSearch = "can_trigger_search"
        case canForceImport = "can_force_import"
    }
}

struct MediaSearchItem: Codable, Identifiable, Hashable, Sendable {
    let mediaId: Int
    let mediaType: MediaType
    let title: String
    let originalTitle: String?
    let year: String?
    let overview: String
    let posterUrl: String?
    let backdropUrl: String?
    let rating: Double?
    let availability: MediaAvailability
    let availabilityLabel: String
    let mediaStatusCode: Int?

    var id: String { "\(mediaType.rawValue)-\(mediaId)" }

    enum CodingKeys: String, CodingKey {
        case mediaId = "id"
        case mediaType = "media_type"
        case title
        case originalTitle = "original_title"
        case year
        case overview
        case posterUrl = "poster_url"
        case backdropUrl = "backdrop_url"
        case rating
        case availability
        case availabilityLabel = "availability_label"
        case mediaStatusCode = "media_status_code"
    }
}

struct SearchResponse: Codable, Sendable {
    let query: String
    let page: Int
    let totalPages: Int
    let totalResults: Int
    let results: [MediaSearchItem]

    enum CodingKeys: String, CodingKey {
        case query
        case page
        case totalPages = "total_pages"
        case totalResults = "total_results"
        case results
    }
}

struct SeasonInfo: Codable, Identifiable, Hashable, Sendable {
    let seasonNumber: Int
    let name: String
    let episodeCount: Int
    let airDate: String?
    let posterUrl: String?
    let availability: MediaAvailability
    let availabilityLabel: String
    let requestable: Bool

    var id: Int { seasonNumber }

    enum CodingKeys: String, CodingKey {
        case seasonNumber = "season_number"
        case name
        case episodeCount = "episode_count"
        case airDate = "air_date"
        case posterUrl = "poster_url"
        case availability
        case availabilityLabel = "availability_label"
        case requestable
    }
}

struct MediaDetailResponse: Codable, Identifiable, Sendable {
    let mediaId: Int
    let mediaType: MediaType
    let title: String
    let originalTitle: String?
    let tagline: String?
    let year: String?
    let overview: String
    let posterUrl: String?
    let backdropUrl: String?
    let rating: Double?
    let runtime: Int?
    let genres: [String]
    let status: String?
    let availability: MediaAvailability
    let availabilityLabel: String
    let numberOfSeasons: Int?
    let numberOfEpisodes: Int?
    let seasons: [SeasonInfo]
    let requestable: Bool
    let diagnostic: MediaDiagnostic?

    var id: String { "\(mediaType.rawValue)-\(mediaId)" }

    enum CodingKeys: String, CodingKey {
        case mediaId = "id"
        case mediaType = "media_type"
        case title
        case originalTitle = "original_title"
        case tagline
        case year
        case overview
        case posterUrl = "poster_url"
        case backdropUrl = "backdrop_url"
        case rating
        case runtime
        case genres
        case status
        case availability
        case availabilityLabel = "availability_label"
        case numberOfSeasons = "number_of_seasons"
        case numberOfEpisodes = "number_of_episodes"
        case seasons
        case requestable
        case diagnostic
    }
}

struct MediaRequestPayload: Encodable, Sendable {
    let mediaType: MediaType
    let mediaId: Int
    let seasons: [Int]?
    let is4k: Bool
    let quality: RequestQuality

    enum CodingKeys: String, CodingKey {
        case mediaType = "media_type"
        case mediaId = "media_id"
        case seasons
        case is4k = "is_4k"
        case quality
    }
}

struct MediaRequestResponse: Codable, Sendable {
    let success: Bool
    let requestId: Int?
    let mediaType: MediaType
    let mediaId: Int
    let status: String
    let quality: String?
    let profileName: String?
    let message: String

    enum CodingKeys: String, CodingKey {
        case success
        case requestId = "request_id"
        case mediaType = "media_type"
        case mediaId = "media_id"
        case status
        case quality
        case profileName = "profile_name"
        case message
    }
}

struct DeleteMediaResponse: Codable, Sendable {
    let success: Bool
    let mediaType: MediaType
    let mediaId: Int
    let deletedFromArr: Bool
    let deletedFromSeerr: Bool
    let removedQueueItems: Int
    let removedTorrents: Int?
    let message: String

    enum CodingKeys: String, CodingKey {
        case success
        case mediaType = "media_type"
        case mediaId = "media_id"
        case deletedFromArr = "deleted_from_arr"
        case deletedFromSeerr = "deleted_from_seerr"
        case removedQueueItems = "removed_queue_items"
        case removedTorrents = "removed_torrents"
        case message
    }
}

struct TriggerSearchResponse: Codable, Sendable {
    let success: Bool
    let service: String
    let message: String
}

struct ForceMediaImportResponse: Codable, Sendable {
    let success: Bool
    let service: String
    let importedFiles: Int
    let commandId: Int?
    let message: String

    enum CodingKeys: String, CodingKey {
        case success
        case service
        case importedFiles = "imported_files"
        case commandId = "command_id"
        case message
    }
}

enum RequestState: String, Codable, Sendable, Hashable {
    case pending
    case approved
    case declined
    case failed

    init(from decoder: Decoder) throws {
        let container = try decoder.singleValueContainer()
        let raw = try container.decode(String.self)
        self = RequestState(rawValue: raw) ?? .pending
    }
}

struct UserRequestItem: Codable, Identifiable, Hashable, Sendable {
    let requestId: Int
    let mediaId: Int
    let mediaType: MediaType
    let title: String
    let year: String?
    let posterUrl: String?
    let backdropUrl: String?
    let rating: Double?
    let availability: MediaAvailability
    let availabilityLabel: String
    let requestStatus: RequestState
    let requestStatusLabel: String
    let requestedSeasons: [Int]
    let requestedBy: String?
    let createdAt: String?
    let is4k: Bool
    let qualityLabel: String?
    let statusStage: DiagnosticStage?
    let statusReason: String?

    var id: Int { requestId }

    var resolvedQualityLabel: String {
        if let qualityLabel, !qualityLabel.isEmpty {
            return qualityLabel
        }
        return is4k ? "4K" : "HD"
    }

    var isDeclinedOrFailed: Bool {
        requestStatus == .declined || requestStatus == .failed
    }

    var isAvailableOrPartial: Bool {
        !isDeclinedOrFailed && (availability == .available || availability == .partiallyAvailable)
    }

    var seasonsSummary: String? {
        guard mediaType == .tv, !requestedSeasons.isEmpty else { return nil }
        if requestedSeasons.count == 1, let first = requestedSeasons.first {
            return "Temp. \(first)"
        }
        let joined = requestedSeasons.prefix(4).map(String.init).joined(separator: ", ")
        return requestedSeasons.count > 4 ? "Temp. \(joined)…" : "Temp. \(joined)"
    }

    enum CodingKeys: String, CodingKey {
        case requestId = "request_id"
        case mediaId = "media_id"
        case mediaType = "media_type"
        case title
        case year
        case posterUrl = "poster_url"
        case backdropUrl = "backdrop_url"
        case rating
        case availability
        case availabilityLabel = "availability_label"
        case requestStatus = "request_status"
        case requestStatusLabel = "request_status_label"
        case requestedSeasons = "requested_seasons"
        case requestedBy = "requested_by"
        case createdAt = "created_at"
        case is4k = "is_4k"
        case qualityLabel = "quality_label"
        case statusStage = "status_stage"
        case statusReason = "status_reason"
    }
}

struct RequestsSummary: Codable, Sendable {
    let totalCount: Int
    let inProgressCount: Int
    let availableCount: Int
    let declinedCount: Int

    static let empty = RequestsSummary(
        totalCount: 0,
        inProgressCount: 0,
        availableCount: 0,
        declinedCount: 0
    )

    enum CodingKeys: String, CodingKey {
        case totalCount = "total_count"
        case inProgressCount = "in_progress_count"
        case availableCount = "available_count"
        case declinedCount = "declined_count"
    }
}

struct RequestsResponse: Codable, Sendable {
    let items: [UserRequestItem]
    let summary: RequestsSummary
}

struct CancelRequestResponse: Codable, Sendable {
    let success: Bool
    let requestId: Int
    let message: String

    enum CodingKeys: String, CodingKey {
        case success
        case requestId = "request_id"
        case message
    }
}
