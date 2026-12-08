import SwiftUI

struct ProfileQuickSwitchButton: View {
    @EnvironmentObject private var settings: AppSettings
    @EnvironmentObject private var exploreVM: ExploreViewModel
    @EnvironmentObject private var requestsVM: RequestsViewModel
    @EnvironmentObject private var downloadsVM: DownloadsViewModel
    @EnvironmentObject private var toast: ToastManager

    private var tint: Color {
        settings.activeProfile == .lan ? AppleTheme.blue : AppleTheme.green
    }

    var body: some View {
        Button {
            Haptics.selection()
            if settings.toggleProfile() {
                toast.show("Perfil activo: \(settings.activeProfile.title)", style: .info, duration: .seconds(2))
                Task {
                    let client = settings.makeAPIClient()
                    await exploreVM.fetchContent(client: client)
                    await requestsVM.refresh(client: client, showLoader: false)
                    await downloadsVM.refresh(client: client, includeSeeding: settings.includeSeeding)
                }
            } else {
                toast.show(
                    "Configura primero tu URL de Tailscale.",
                    style: .warning,
                    actionTitle: "Ajustes",
                    actionTag: "settings"
                )
            }
        } label: {
            buttonLabel
        }
        .accessibilityLabel("Cambiar entre perfil Casa (LAN) y Fuera (Tailscale)")
    }

    @ViewBuilder
    private var buttonLabel: some View {
        let content = HStack(spacing: 5) {
            Circle()
                .fill(tint)
                .frame(width: 6.5, height: 6.5)
            Image(systemName: settings.activeProfile.systemImage)
                .font(.system(size: 12, weight: .semibold))
                .foregroundStyle(tint)
            Text(settings.activeProfile.shortLabel)
                .font(.system(size: 13, weight: .semibold, design: .rounded))
                .foregroundStyle(.white)
                .lineLimit(1)
                .fixedSize(horizontal: true, vertical: false)
        }

        // En iOS 26/27, el ToolbarItem ya envuelve el botón en una cápsula Liquid Glass nativa;
        // evitar envolverlo de nuevo elimina la doble burbuja y evita recortar el texto.
        #if compiler(>=6.2)
        if #available(iOS 26.0, *) {
            content
                .padding(.horizontal, 4)
        } else {
            legacyCapsule(content)
        }
        #else
        legacyCapsule(content)
        #endif
    }

    @ViewBuilder
    private func legacyCapsule<V: View>(_ content: V) -> some View {
        content
            .padding(.horizontal, 10)
            .padding(.vertical, 5)
            .background(.ultraThinMaterial, in: Capsule())
            .overlay(Capsule().strokeBorder(tint.opacity(0.4), lineWidth: 0.7))
    }
}
