import Foundation

struct ServiceHealth: Codable, Identifiable, Sendable {
    let name: String
    let configured: Bool
    let status: String
    let latencyMs: Double?
    let version: String?
    let detail: String?

    var id: String { name }

    var displayName: String {
        switch name.lowercased() {
        case "seerr": return "Seerr / Jellyseerr"
        case "radarr": return "Radarr (Películas)"
        case "sonarr": return "Sonarr (Series)"
        case "qbittorrent": return "qBittorrent"
        default: return name.capitalized
        }
    }

    enum CodingKeys: String, CodingKey {
        case name
        case configured
        case status
        case latencyMs = "latency_ms"
        case version
        case detail
    }
}

struct HealthResponse: Codable, Sendable {
    let status: String
    let app: String
    let version: String
    let timestamp: String
    let services: [String: ServiceHealth]

    var orderedServices: [ServiceHealth] {
        let order = ["seerr", "radarr", "sonarr", "qbittorrent"]
        return order.compactMap { services[$0] }
    }
}
