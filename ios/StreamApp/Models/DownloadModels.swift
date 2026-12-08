import Foundation

enum DownloadSource: String, Codable, Sendable, Hashable {
    case radarr
    case sonarr
    case qbittorrent

    var displayName: String {
        switch self {
        case .radarr: return "Radarr"
        case .sonarr: return "Sonarr"
        case .qbittorrent: return "qBittorrent"
        }
    }
}

enum DownloadMediaType: String, Codable, Sendable, Hashable {
    case movie
    case tv
    case other

    var systemImage: String {
        switch self {
        case .movie: return "film.fill"
        case .tv: return "tv.fill"
        case .other: return "arrow.down.circle.fill"
        }
    }
}

enum DownloadState: String, Codable, Sendable, Hashable {
    case downloading
    case importing
    case paused
    case queued
    case stalled
    case seeding
    case warning
    case error
    case unknown

    init(from decoder: Decoder) throws {
        let container = try decoder.singleValueContainer()
        let raw = try container.decode(String.self)
        self = DownloadState(rawValue: raw) ?? .unknown
    }
}

struct DownloadItem: Codable, Identifiable, Hashable, Sendable {
    let itemId: String
    let source: DownloadSource
    let mediaType: DownloadMediaType
    let title: String
    let subtitle: String?
    let releaseName: String?
    let torrentHash: String?
    let state: DownloadState
    let stateLabel: String
    let quality: String
    let languages: [String]
    let progress: Double
    let downloadSpeedBps: Int
    let downloadSpeedHuman: String
    let downloadedBytes: Int
    let totalBytes: Int
    let sizeHuman: String
    let etaSeconds: Int?
    let etaHuman: String
    let hasAlert: Bool
    let alertLevel: String?
    let alertMessages: [String]
    let canBlocklist: Bool
    let episodeCount: Int

    /// Identificador compuesto para evitar colisiones entre IDs de Radarr y Sonarr
    var id: String { "\(source.rawValue):\(itemId)" }

    enum CodingKeys: String, CodingKey {
        case itemId = "id"
        case source
        case mediaType = "media_type"
        case title
        case subtitle
        case releaseName = "release_name"
        case torrentHash = "torrent_hash"
        case state
        case stateLabel = "state_label"
        case quality
        case languages
        case progress
        case downloadSpeedBps = "download_speed_bps"
        case downloadSpeedHuman = "download_speed_human"
        case downloadedBytes = "downloaded_bytes"
        case totalBytes = "total_bytes"
        case sizeHuman = "size_human"
        case etaSeconds = "eta_seconds"
        case etaHuman = "eta_human"
        case hasAlert = "has_alert"
        case alertLevel = "alert_level"
        case alertMessages = "alert_messages"
        case canBlocklist = "can_blocklist"
        case episodeCount = "episode_count"
    }
}

struct ServiceStatusNote: Codable, Identifiable, Sendable {
    let service: DownloadSource
    let ok: Bool
    let configured: Bool
    let error: String?

    var id: String { service.rawValue }
}

struct DownloadsSummary: Codable, Sendable {
    let activeCount: Int
    let totalCount: Int
    let totalSpeedBps: Int
    let totalSpeedHuman: String
    let warningsCount: Int

    static let empty = DownloadsSummary(
        activeCount: 0,
        totalCount: 0,
        totalSpeedBps: 0,
        totalSpeedHuman: "0 B/s",
        warningsCount: 0
    )

    enum CodingKeys: String, CodingKey {
        case activeCount = "active_count"
        case totalCount = "total_count"
        case totalSpeedBps = "total_speed_bps"
        case totalSpeedHuman = "total_speed_human"
        case warningsCount = "warnings_count"
    }
}

struct DownloadsResponse: Codable, Sendable {
    let items: [DownloadItem]
    let summary: DownloadsSummary
    let services: [ServiceStatusNote]
    let updatedAt: String

    enum CodingKeys: String, CodingKey {
        case items
        case summary
        case services
        case updatedAt = "updated_at"
    }
}

struct DeleteDownloadResponse: Codable, Sendable {
    let success: Bool
    let source: DownloadSource
    let id: String
    let removeFromClient: Bool
    let blocklist: Bool
    let deleteMedia: Bool?
    let message: String

    enum CodingKeys: String, CodingKey {
        case success
        case source
        case id
        case removeFromClient = "remove_from_client"
        case blocklist
        case deleteMedia = "delete_media"
        case message
    }
}
