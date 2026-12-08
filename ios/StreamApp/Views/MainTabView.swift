import SwiftUI

enum AppTab: Hashable {
    case explore
    case downloads
    case settings
}

struct MainTabView: View {
    @Environment(\.scenePhase) private var scenePhase
    @EnvironmentObject private var settings: AppSettings
    @EnvironmentObject private var downloadsVM: DownloadsViewModel
    @EnvironmentObject private var toast: ToastManager

    @State private var selectedTab: AppTab = .explore

    var body: some View {
        ZStack(alignment: .top) {
            TabView(selection: $selectedTab) {
                ExploreView()
                    .tabItem {
                        Label("Explorar", systemImage: "magnifyingglass")
                    }
                    .tag(AppTab.explore)

                DownloadsView()
                    .tabItem {
                        Label("Descargas", systemImage: "arrow.down.circle.fill")
                    }
                    .badge(downloadsVM.summary.activeCount)
                    .tag(AppTab.downloads)

                SettingsView()
                    .tabItem {
                        Label("Ajustes", systemImage: "gearshape.fill")
                    }
                    .tag(AppTab.settings)
            }
            .liquidTabBarMinimizeOnScroll()

            if let message = toast.current {
                ToastBannerView(
                    message: message,
                    onDismiss: { toast.dismiss() },
                    onAction: message.actionTitle != nil ? { toast.triggerAction(for: message) } : nil
                )
                .padding(.top, 8)
                .transition(.move(edge: .top).combined(with: .opacity))
                .zIndex(100)
            }
        }
        .onAppear {
            syncPolling()
        }
        .onChange(of: toast.pendingNavigationTab) { _, target in
            if let target {
                selectedTab = target
                toast.pendingNavigationTab = nil
            }
        }
        .onChange(of: selectedTab) { _, _ in
            Haptics.selection()
            syncPolling()
        }
        .onChange(of: scenePhase) { _, _ in
            syncPolling()
        }
        .onChange(of: settings.connectionSignature) { _, _ in
            syncPolling()
        }
    }

    private func syncPolling() {
        guard scenePhase == .active else {
            downloadsVM.stopPolling()
            return
        }

        let currentSettings = settings
        downloadsVM.startPolling(
            clientProvider: { currentSettings.makeAPIClient() },
            includeSeedingProvider: { currentSettings.includeSeeding },
            isDownloadsTabActive: selectedTab == .downloads
        )
    }
}
