import SwiftUI

struct ProfileQuickSwitchButton: View {
    @EnvironmentObject private var settings: AppSettings
    @EnvironmentObject private var exploreVM: ExploreViewModel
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
                    await downloadsVM.refresh(client: client, includeSeeding: settings.includeSeeding)
                }
            } else {
                toast.show("Configura primero tu URL de Tailscale en Ajustes.", style: .warning)
            }
        } label: {
            HStack(spacing: 5) {
                Circle()
                    .fill(tint)
                    .frame(width: 6, height: 6)
                Image(systemName: settings.activeProfile.systemImage)
                    .font(.system(size: 11, weight: .semibold))
                Text(settings.activeProfile.shortLabel)
                    .font(.system(size: 12, weight: .semibold, design: .rounded))
            }
            .foregroundStyle(.white.opacity(0.96))
            .padding(.horizontal, 11)
            .padding(.vertical, 6)
            .liquidGlassCapsule(tint: tint, interactive: true)
        }
        .buttonStyle(AppleScaleButtonStyle(pressedScale: 0.94))
        .accessibilityLabel("Cambiar entre perfil Casa (LAN) y Fuera (Tailscale)")
    }
}
