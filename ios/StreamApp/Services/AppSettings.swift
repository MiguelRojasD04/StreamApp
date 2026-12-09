import Combine
import Foundation

enum ServerProfile: String, CaseIterable, Identifiable, Sendable {
    case lan
    case remote

    var id: String { rawValue }

    var title: String {
        switch self {
        case .lan: return "Casa (LAN)"
        case .remote: return "Fuera (Tailscale)"
        }
    }

    var shortLabel: String {
        switch self {
        case .lan: return "Casa"
        case .remote: return "Tailscale"
        }
    }

    var systemImage: String {
        switch self {
        case .lan: return "house.fill"
        case .remote: return "network"
        }
    }
}

@MainActor
final class AppSettings: ObservableObject {
    private static let activeProfileKey = "streamapp.active_profile"
    private static let lanURLKey = "streamapp.lan_url"
    private static let remoteURLKey = "streamapp.remote_url"
    private static let includeSeedingKey = "streamapp.include_seeding"
    private static let preferredQualityKey = "streamapp.preferred_quality"
    private static let tokenAccountKey = "app_token"

    static let defaultLanURL = "http://192.168.18.172:8090"

    @Published var activeProfile: ServerProfile {
        didSet {
            UserDefaults.standard.set(activeProfile.rawValue, forKey: Self.activeProfileKey)
        }
    }

    @Published var lanURL: String {
        didSet {
            UserDefaults.standard.set(lanURL, forKey: Self.lanURLKey)
        }
    }

    @Published var remoteURL: String {
        didSet {
            UserDefaults.standard.set(remoteURL, forKey: Self.remoteURLKey)
        }
    }

    @Published var appToken: String {
        didSet {
            KeychainStore.save(appToken, account: Self.tokenAccountKey)
        }
    }

    @Published var includeSeeding: Bool {
        didSet {
            UserDefaults.standard.set(includeSeeding, forKey: Self.includeSeedingKey)
        }
    }

    @Published var preferredQuality: RequestQuality {
        didSet {
            UserDefaults.standard.set(preferredQuality.rawValue, forKey: Self.preferredQualityKey)
        }
    }

    init() {
        let savedProfile = UserDefaults.standard.string(forKey: Self.activeProfileKey)
        self.activeProfile = ServerProfile(rawValue: savedProfile ?? "") ?? .lan

        let savedLan = UserDefaults.standard.string(forKey: Self.lanURLKey)
        self.lanURL = (savedLan?.isEmpty == false) ? savedLan! : Self.defaultLanURL

        self.remoteURL = UserDefaults.standard.string(forKey: Self.remoteURLKey) ?? ""
        self.appToken = KeychainStore.load(account: Self.tokenAccountKey)
        self.includeSeeding = UserDefaults.standard.bool(forKey: Self.includeSeedingKey)
        let savedQuality = UserDefaults.standard.string(forKey: Self.preferredQualityKey)
        self.preferredQuality = RequestQuality(rawValue: savedQuality ?? "") ?? .hd
    }

    var activeURLString: String {
        switch activeProfile {
        case .lan: return lanURL
        case .remote: return remoteURL
        }
    }

    var hasRemoteConfigured: Bool {
        normalizeURL(remoteURL) != nil
    }

    var normalizedBaseURL: URL? {
        normalizeURL(activeURLString)
    }

    /// Cambia cuando se modifica perfil, URLs o token (para reiniciar polling/recargas)
    var connectionSignature: String {
        "\(activeProfile.rawValue)|\(lanURL)|\(remoteURL)|\(appToken.count)"
    }

    func makeAPIClient() -> APIClient? {
        guard let url = normalizedBaseURL else { return nil }
        return APIClient(baseURL: url, appToken: appToken)
    }

    func toggleProfile() -> Bool {
        if activeProfile == .lan {
            guard hasRemoteConfigured else { return false }
            activeProfile = .remote
            return true
        } else {
            activeProfile = .lan
            return true
        }
    }

    func resetLanToDefault() {
        lanURL = Self.defaultLanURL
    }

    private func normalizeURL(_ raw: String) -> URL? {
        var cleaned = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleaned.isEmpty else { return nil }
        if !cleaned.lowercased().hasPrefix("http://") && !cleaned.lowercased().hasPrefix("https://") {
            cleaned = "http://\(cleaned)"
        }
        while cleaned.hasSuffix("/") {
            cleaned.removeLast()
        }
        return URL(string: cleaned)
    }
}
