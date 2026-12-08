import SwiftUI

@main
struct StreamAppApp: App {
    @StateObject private var settings = AppSettings()
    @StateObject private var toast = ToastManager()
    @StateObject private var exploreVM = ExploreViewModel()
    @StateObject private var downloadsVM = DownloadsViewModel()

    var body: some Scene {
        WindowGroup {
            MainTabView()
                .environmentObject(settings)
                .environmentObject(toast)
                .environmentObject(exploreVM)
                .environmentObject(downloadsVM)
                .preferredColorScheme(.dark)
                .tint(Color("AccentColor"))
        }
    }
}
