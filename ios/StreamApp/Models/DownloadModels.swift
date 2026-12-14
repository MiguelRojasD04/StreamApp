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
    let canForceImport: Bool?
    let episodeCount: Int
    let seriesId: Int?
    let seriesTitle: String?
    let seasonNumber: Int?
    let episodeNumber: Int?
    let episodeCode: String?

    /// Identificador compuesto para evitar colisiones entre IDs de Radarr y Sonarr
    var id: String { "\(source.rawValue):\(itemId)" }

    var isForceImportAvailable: Bool { canForceImport == true }

    /// Nombre de serie efectivo (con fallback por título para retrocompatibilidad)
    var resolvedSeriesTitle: String? {
        if let seriesTitle, !seriesTitle.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            return seriesTitle.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        guard source == .sonarr else { return nil }
        if let range = title.range(of: " - S") {
            let prefix = String(title[..<range.lowerBound]).trimmingCharacters(in: .whitespacesAndNewlines)
            return prefix.isEmpty ? nil : prefix
        }
        return nil
    }

    /// Clave estable de agrupación para capítulos de una misma serie en Sonarr
    var seriesGroupKey: String? {
        guard source == .sonarr else { return nil }
        if let seriesId, seriesId > 0 {
            return "sonarr-series:\(seriesId)"
        }
        if let name = resolvedSeriesTitle {
            return "sonarr-title:\(name.lowercased())"
        }
        return nil
    }

    /// Código corto del episodio (ej. S01E02) para la vista expandida de serie
    var resolvedEpisodeCode: String {
        if let episodeCode, !episodeCode.isEmpty {
            return episodeCode
        }
        if let s = seasonNumber, let e = episodeNumber {
            return String(format: "S%02dE%02d", s, e)
        }
        if let range = title.range(of: " - ") {
            let suffix = String(title[range.upperBound...]).trimmingCharacters(in: .whitespacesAndNewlines)
            if !suffix.isEmpty { return suffix }
        }
        return title
    }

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
        case canForceImport = "can_force_import"
        case episodeCount = "episode_count"
        case seriesId = "series_id"
        case seriesTitle = "series_title"
        case seasonNumber = "season_number"
        case episodeNumber = "episode_number"
        case episodeCode = "episode_code"
    }
}

struct SeriesDownloadGroup: Identifiable, Hashable, Sendable {
    let id: String
    let seriesTitle: String
    let items: [DownloadItem]

    var totalEpisodeCount: Int {
        items.reduce(0) { $0 + max(1, $1.episodeCount) }
    }

    var totalSpeedBps: Int {
        items.reduce(0) { $0 + max(0, $1.downloadSpeedBps) }
    }

    var downloadedBytes: Int {
        items.reduce(0) { $0 + max(0, $1.downloadedBytes) }
    }

    var totalBytes: Int {
        items.reduce(0) { $0 + max(0, $1.totalBytes) }
    }

    var progress: Double {
        if totalBytes > 0 {
            return min(100.0, max(0.0, (Double(downloadedBytes) / Double(totalBytes)) * 100.0))
        }
        guard !items.isEmpty else { return 0.0 }
        return items.reduce(0.0) { $0 + $1.progress } / Double(items.count)
    }

    var totalSpeedHuman: String {
        totalSpeedBps > 0 ? "\(Self.formatBytes(totalSpeedBps))/s" : "0 B/s"
    }

    var sizeHuman: String {
        "\(Self.formatBytes(downloadedBytes)) / \(Self.formatBytes(totalBytes))"
    }

    var etaHuman: String {
        let remaining = max(0, totalBytes - downloadedBytes)
        if totalSpeedBps > 0 && remaining > 0 {
            return Self.formatEta(remaining / totalSpeedBps)
        }
        let validEtas = items.compactMap(\.etaSeconds).filter { $0 >= 0 && $0 < 8_640_000 }
        if let maxEta = validEtas.max() {
            return Self.formatEta(maxEta)
        }
        return aggregateState == .importing || aggregateState == .seeding ? "—" : "∞"
    }

    var alertCount: Int {
        items.filter(\.hasAlert).count
    }

    var hasError: Bool {
        items.contains { $0.alertLevel == "error" || $0.state == .error }
    }

    var hasWarning: Bool {
        items.contains { $0.hasAlert || $0.state == .warning }
    }

    var aggregateState: DownloadState {
        if items.contains(where: { $0.state == .error }) { return .error }
        if items.contains(where: { $0.state == .warning }) { return .warning }
        if items.contains(where: { $0.state == .downloading }) { return .downloading }
        if items.contains(where: { $0.state == .importing }) { return .importing }
        if items.contains(where: { $0.state == .stalled }) { return .stalled }
        if items.contains(where: { $0.state == .queued }) { return .queued }
        if items.contains(where: { $0.state == .paused }) { return .paused }
        if items.allSatisfy({ $0.state == .seeding }) { return .seeding }
        return items.first?.state ?? .unknown
    }

    var aggregateStateLabel: String {
        switch aggregateState {
        case .downloading: return "Descargando"
        case .importing: return "Importando"
        case .paused: return "Pausado"
        case .queued: return "En cola"
        case .stalled: return "Sin fuentes"
        case .seeding: return "Completado"
        case .warning: return "Con avisos"
        case .error: return "Error"
        case .unknown: return "En proceso"
        }
    }

    var uniqueQualities: [String] {
        var seen: [String] = []
        for item in items where !item.quality.isEmpty && !seen.contains(item.quality) {
            seen.append(item.quality)
        }
        return seen
    }

    var uniqueLanguages: [String] {
        var seen: [String] = []
        for item in items {
            for lang in item.languages where !seen.contains(lang) {
                seen.append(lang)
            }
        }
        return seen
    }

    var combinedQueueIds: String {
        var ids: [String] = []
        for item in items {
            for part in item.itemId.split(separator: ",").map(String.init) where !ids.contains(part) {
                ids.append(part)
            }
        }
        return ids.joined(separator: ",")
    }

    /// Genera un DownloadItem sintético para cancelar todos los episodios del grupo o borrar la serie completa.
    var asGroupDeleteItem: DownloadItem {
        DownloadItem(
            itemId: combinedQueueIds,
            source: .sonarr,
            mediaType: .tv,
            title: seriesTitle,
            subtitle: "\(items.count) descargas agrupadas · \(totalEpisodeCount) episodios",
            releaseName: nil,
            torrentHash: nil,
            state: aggregateState,
            stateLabel: aggregateStateLabel,
            quality: uniqueQualities.first ?? "Desconocida",
            languages: uniqueLanguages,
            progress: progress,
            downloadSpeedBps: totalSpeedBps,
            downloadSpeedHuman: totalSpeedHuman,
            downloadedBytes: downloadedBytes,
            totalBytes: totalBytes,
            sizeHuman: sizeHuman,
            etaSeconds: nil,
            etaHuman: etaHuman,
            hasAlert: hasWarning || hasError,
            alertLevel: hasError ? "error" : (hasWarning ? "warning" : nil),
            alertMessages: [],
            canBlocklist: true,
            canForceImport: nil,
            episodeCount: totalEpisodeCount,
            seriesId: items.first?.seriesId,
            seriesTitle: seriesTitle,
            seasonNumber: items.first?.seasonNumber,
            episodeNumber: items.first?.episodeNumber,
            episodeCode: nil
        )
    }

    private static func formatBytes(_ bytes: Int) -> String {
        var size = Double(max(0, bytes))
        let units = ["B", "KB", "MB", "GB", "TB"]
        for unit in units {
            if size < 1024.0 || unit == units.last {
                if unit == "B" { return "\(Int(size)) B" }
                if (unit == "KB" || unit == "MB") && size >= 100 {
                    return String(format: "%.0f %@", size, unit)
                }
                return String(format: "%.1f %@", size, unit)
            }
            size /= 1024.0
        }
        return "0 B"
    }

    private static func formatEta(_ seconds: Int) -> String {
        if seconds <= 0 { return "0s" }
        let days = seconds / 86400
        let hours = (seconds % 86400) / 3600
        let minutes = (seconds % 3600) / 60
        let secs = seconds % 60
        if days > 0 { return String(format: "%dd %02dh", days, hours) }
        if hours > 0 { return String(format: "%dh %02dm", hours, minutes) }
        if minutes > 0 { return String(format: "%dm %02ds", minutes, secs) }
        return "\(secs)s"
    }
}

enum DownloadDisplayEntry: Identifiable, Hashable, Sendable {
    case single(DownloadItem)
    case seriesGroup(SeriesDownloadGroup)

    var id: String {
        switch self {
        case .single(let item): return "single:\(item.id)"
        case .seriesGroup(let group): return "group:\(group.id)"
        }
    }
}

struct ServiceStatusNote: Codable, Identifiable, Equatable, Sendable {
    let service: DownloadSource
    let ok: Bool
    let configured: Bool
    let error: String?

    var id: String { service.rawValue }
}

struct DownloadsSummary: Codable, Equatable, Sendable {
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

struct ForceImportResponse: Codable, Sendable {
    let success: Bool
    let source: DownloadSource
    let id: String
    let importedFiles: Int
    let commandId: Int?
    let message: String

    enum CodingKeys: String, CodingKey {
        case success
        case source
        case id
        case importedFiles = "imported_files"
        case commandId = "command_id"
        case message
    }
}
