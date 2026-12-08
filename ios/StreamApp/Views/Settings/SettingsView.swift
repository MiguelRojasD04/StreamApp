import SwiftUI

struct SettingsView: View {
    @EnvironmentObject private var settings: AppSettings
    @EnvironmentObject private var exploreVM: ExploreViewModel
    @EnvironmentObject private var requestsVM: RequestsViewModel
    @EnvironmentObject private var downloadsVM: DownloadsViewModel
    @EnvironmentObject private var toast: ToastManager

    @State private var draftLanURL: String = ""
    @State private var draftRemoteURL: String = ""
    @State private var draftToken: String = ""
    @State private var revealToken: Bool = false

    @State private var health: HealthResponse?
    @State private var isCheckingHealth: Bool = false
    @State private var healthError: String?

    var body: some View {
        NavigationStack {
            Form {
                // Tarjeta de identidad superior estilo iOS 18 Settings
                Section {
                    HStack(spacing: 14) {
                        ZStack {
                            RoundedRectangle(cornerRadius: 14, style: .continuous)
                                .fill(
                                    LinearGradient(
                                        colors: [AppleTheme.cyan, AppleTheme.blue, AppleTheme.indigo],
                                        startPoint: .topLeading,
                                        endPoint: .bottomTrailing
                                    )
                                )
                                .frame(width: 52, height: 52)
                            Image(systemName: "play.fill")
                                .font(.title3.weight(.bold))
                                .foregroundStyle(.white)
                        }
                        .shadow(color: AppleTheme.blue.opacity(0.35), radius: 10, y: 4)

                        VStack(alignment: .leading, spacing: 3) {
                            Text("StreamApp")
                                .font(.system(.headline, design: .default).weight(.bold))
                            HStack(spacing: 6) {
                                Circle()
                                    .fill(health?.status == "ok" ? AppleTheme.green : (healthError != nil ? AppleTheme.red : AppleTheme.orange))
                                    .frame(width: 7, height: 7)
                                Text(settings.activeProfile.title)
                                    .font(.system(.caption, design: .rounded).weight(.semibold))
                                    .foregroundStyle(.secondary)
                            }
                            Text(settings.activeURLString.isEmpty ? "Sin URL configurada" : settings.activeURLString)
                                .font(.caption2.monospaced())
                                .foregroundStyle(.tertiary)
                                .lineLimit(1)
                                .truncationMode(.middle)
                        }
                    }
                    .padding(.vertical, 4)
                }

                // Selector rápido de perfil (Casa LAN / Fuera Tailscale)
                Section {
                    Picker("Perfil de conexión", selection: $settings.activeProfile) {
                        ForEach(ServerProfile.allCases) { profile in
                            Label(profile.title, systemImage: profile.systemImage)
                                .tag(profile)
                        }
                    }
                    .pickerStyle(.segmented)
                    .onChange(of: settings.activeProfile) { _, newProfile in
                        Haptics.selection()
                        toast.show("Perfil activo: \(newProfile.title)", style: .info, duration: .seconds(2))
                        Task { await syncAfterConnectionChange() }
                    }
                } header: {
                    Text("Perfil rápido de red")
                } footer: {
                    Text("Cambia con un toque entre tu red doméstica (LAN) y el acceso externo por Tailscale / HTTPS.")
                }

                // Direcciones de ambos perfiles con iconos estilo Ajustes de Apple
                Section {
                    HStack(spacing: 12) {
                        SettingsIconBadge(systemName: "house.fill", color: AppleTheme.blue)
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Casa (LAN)")
                                .font(.caption.weight(.semibold))
                                .foregroundStyle(.secondary)
                            TextField("http://192.168.18.172:8090", text: $draftLanURL)
                                .font(.subheadline.monospaced())
                                .keyboardType(.URL)
                                .textInputAutocapitalization(.never)
                                .autocorrectionDisabled(true)
                        }
                    }

                    HStack(spacing: 12) {
                        SettingsIconBadge(systemName: "network", color: AppleTheme.green)
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Fuera (Tailscale / HTTPS)")
                                .font(.caption.weight(.semibold))
                                .foregroundStyle(.secondary)
                            TextField("http://100.x.x.x:8090 o https://...", text: $draftRemoteURL)
                                .font(.subheadline.monospaced())
                                .keyboardType(.URL)
                                .textInputAutocapitalization(.never)
                                .autocorrectionDisabled(true)
                        }
                    }

                    Button {
                        Haptics.medium()
                        saveConnectionSettings()
                    } label: {
                        HStack(spacing: 12) {
                            SettingsIconBadge(systemName: "checkmark.circle.fill", color: AppleTheme.blue)
                            Text("Guardar y probar conexión")
                                .fontWeight(.semibold)
                        }
                    }

                    if draftLanURL != AppSettings.defaultLanURL {
                        Button("Restaurar LAN por defecto (192.168.18.172:8090)", role: .destructive) {
                            Haptics.light()
                            settings.resetLanToDefault()
                            draftLanURL = settings.lanURL
                            Task { await syncAfterConnectionChange() }
                        }
                    }
                } header: {
                    Text("Direcciones del BFF (Docker)")
                }

                // Seguridad opcional (APP_TOKEN -> X-App-Token)
                Section {
                    HStack(spacing: 12) {
                        SettingsIconBadge(systemName: "key.fill", color: AppleTheme.indigo)
                        Group {
                            if revealToken {
                                TextField("Opcional (APP_TOKEN)", text: $draftToken)
                                    .textInputAutocapitalization(.never)
                                    .autocorrectionDisabled(true)
                            } else {
                                SecureField("Opcional (APP_TOKEN)", text: $draftToken)
                                    .textInputAutocapitalization(.never)
                                    .autocorrectionDisabled(true)
                            }
                        }

                        Button {
                            revealToken.toggle()
                        } label: {
                            Image(systemName: revealToken ? "eye.slash" : "eye")
                                .foregroundStyle(.secondary)
                        }
                        .buttonStyle(.plain)
                    }

                    if !draftToken.isEmpty {
                        Button("Borrar token guardado", role: .destructive) {
                            Haptics.light()
                            draftToken = ""
                            settings.appToken = ""
                            toast.show("Token eliminado.", style: .info)
                            Task { await syncAfterConnectionChange() }
                        }
                    }
                } header: {
                    Text("Seguridad (X-App-Token)")
                } footer: {
                    Text("Déjalo vacío si APP_TOKEN está vacío en tu .env del servidor. Se guarda en el Keychain de iOS y se envía en la cabecera X-App-Token.")
                }

                // Preferencias de descargas
                Section {
                    HStack(spacing: 12) {
                        SettingsIconBadge(systemName: "arrow.down.circle.fill", color: AppleTheme.cyan)
                        Toggle("Mostrar completados (seeding)", isOn: $settings.includeSeeding)
                    }
                } header: {
                    Text("Monitor de descargas")
                }

                // Diagnóstico en vivo (/api/health)
                Section {
                    if isCheckingHealth && health == nil {
                        HStack(spacing: 10) {
                            ProgressView()
                            Text("Comprobando Seerr, Radarr, Sonarr y qBittorrent...")
                                .font(.subheadline)
                                .foregroundStyle(.secondary)
                        }
                    } else if let error = healthError {
                        VStack(alignment: .leading, spacing: 6) {
                            Label("Sin conexión con el BFF", systemImage: "xmark.octagon.fill")
                                .foregroundStyle(AppleTheme.red)
                                .font(.subheadline.weight(.semibold))
                            Text(error)
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                    } else if let health {
                        ForEach(health.orderedServices) { svc in
                            HStack(spacing: 12) {
                                Circle()
                                    .fill(statusColor(svc.status))
                                    .frame(width: 9, height: 9)
                                    .shadow(color: statusColor(svc.status).opacity(0.6), radius: 3)

                                VStack(alignment: .leading, spacing: 2) {
                                    Text(svc.displayName)
                                        .font(.subheadline.weight(.semibold))
                                    Text(serviceSubtitle(svc))
                                        .font(.caption)
                                        .foregroundStyle(.secondary)
                                        .lineLimit(2)
                                }

                                Spacer()

                                if svc.status == "ok", let ms = svc.latencyMs {
                                    Text("\(Int(ms.rounded())) ms")
                                        .font(.system(.caption, design: .rounded).weight(.bold))
                                        .monospacedDigit()
                                        .foregroundStyle(AppleTheme.green)
                                } else {
                                    Text(svc.configured ? "Error" : "Sin config")
                                        .font(.system(.caption, design: .rounded).weight(.semibold))
                                        .foregroundStyle(svc.configured ? AppleTheme.red : .secondary)
                                }
                            }
                            .padding(.vertical, 2)
                        }
                    }

                    Button {
                        Haptics.light()
                        Task { await checkHealth() }
                    } label: {
                        HStack(spacing: 12) {
                            SettingsIconBadge(systemName: "heart.text.square.fill", color: .pink)
                            Text("Comprobar estado ahora")
                            Spacer()
                            if isCheckingHealth {
                                ProgressView()
                            }
                        }
                    }
                    .disabled(isCheckingHealth)
                } header: {
                    Text("Estado del Stack (/api/health)")
                }

                Section {
                    HStack {
                        Text("App iOS")
                        Spacer()
                        Text(appVersionDisplay)
                            .font(.system(.subheadline, design: .rounded).weight(.semibold))
                            .monospacedDigit()
                            .foregroundStyle(.secondary)
                    }
                    HStack {
                        Text("Servidor BFF")
                        Spacer()
                        if let serverVer = health?.version {
                            HStack(spacing: 6) {
                                if serverVer != appShortVersion {
                                    Text("Desactualizado")
                                        .font(.caption2.weight(.semibold))
                                        .foregroundStyle(AppleTheme.orange)
                                        .padding(.horizontal, 6)
                                        .padding(.vertical, 2)
                                        .background(AppleTheme.orange.opacity(0.16), in: Capsule())
                                }
                                Text("v\(serverVer)")
                                    .font(.system(.subheadline, design: .rounded).weight(.semibold))
                                    .monospacedDigit()
                                    .foregroundStyle(serverVer == appShortVersion ? AppleTheme.green : AppleTheme.orange)
                            }
                        } else {
                            Text("—")
                                .foregroundStyle(.tertiary)
                        }
                    }
                    HStack {
                        Text("Arquitectura")
                        Spacer()
                        Text("SwiftUI + FastAPI BFF")
                            .foregroundStyle(.secondary)
                    }
                } header: {
                    Text("Acerca de StreamApp")
                }
            }
            .scrollContentBackground(.hidden)
            .background(AppleTheme.ambientBackdrop(tint: AppleTheme.indigo))
            .navigationTitle("Ajustes")
            .onAppear {
                if draftLanURL.isEmpty { draftLanURL = settings.lanURL }
                if draftRemoteURL.isEmpty { draftRemoteURL = settings.remoteURL }
                if draftToken.isEmpty { draftToken = settings.appToken }
            }
            .task {
                await checkHealth()
            }
        }
    }

    private var appShortVersion: String {
        (Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String) ?? "1.3.0"
    }

    private var appBuildNumber: String {
        (Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String) ?? "1"
    }

    private var appVersionDisplay: String {
        "v\(appShortVersion) (build \(appBuildNumber))"
    }

    private func saveConnectionSettings() {
        let cleanedLan = draftLanURL.trimmingCharacters(in: .whitespacesAndNewlines)
        let cleanedRemote = draftRemoteURL.trimmingCharacters(in: .whitespacesAndNewlines)
        let cleanedToken = draftToken.trimmingCharacters(in: .whitespacesAndNewlines)

        if settings.activeProfile == .lan && cleanedLan.isEmpty {
            toast.show("La URL de Casa (LAN) no puede estar vacía.", style: .warning)
            return
        }
        if settings.activeProfile == .remote && cleanedRemote.isEmpty {
            toast.show("Introduce tu URL de Tailscale / HTTPS para este perfil.", style: .warning)
            return
        }

        settings.lanURL = cleanedLan
        settings.remoteURL = cleanedRemote
        settings.appToken = cleanedToken

        draftLanURL = cleanedLan
        draftRemoteURL = cleanedRemote
        draftToken = cleanedToken

        toast.show("Configuración guardada.", style: .success)
        Task { await syncAfterConnectionChange() }
    }

    private func syncAfterConnectionChange() async {
        await checkHealth()
        let client = settings.makeAPIClient()
        await exploreVM.fetchContent(client: client)
        await requestsVM.refresh(client: client, showLoader: false)
        await downloadsVM.refresh(client: client, includeSeeding: settings.includeSeeding)
    }

    private func checkHealth() async {
        guard let client = settings.makeAPIClient() else {
            healthError = APIError.invalidServerURL.localizedDescription
            health = nil
            return
        }

        isCheckingHealth = true
        healthError = nil
        defer { isCheckingHealth = false }

        do {
            health = try await client.getHealth()
        } catch {
            health = nil
            healthError = error.localizedDescription
        }
    }

    private func statusColor(_ status: String) -> Color {
        switch status {
        case "ok": return AppleTheme.green
        case "unconfigured": return .gray
        default: return AppleTheme.red
        }
    }

    private func serviceSubtitle(_ svc: ServiceHealth) -> String {
        if let ver = svc.version, !ver.isEmpty {
            return "v\(ver) · \(svc.detail ?? "Conectado")"
        }
        return svc.detail ?? "Sin información"
    }
}
