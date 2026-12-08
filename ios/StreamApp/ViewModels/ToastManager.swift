import Foundation
import SwiftUI

enum ToastStyle {
    case success
    case error
    case warning
    case info

    var icon: String {
        switch self {
        case .success: return "checkmark.circle.fill"
        case .error: return "xmark.octagon.fill"
        case .warning: return "exclamationmark.triangle.fill"
        case .info: return "info.circle.fill"
        }
    }

    var tint: Color {
        switch self {
        case .success: return .green
        case .error: return .red
        case .warning: return .orange
        case .info: return .blue
        }
    }
}

struct ToastMessage: Identifiable, Equatable {
    let id = UUID()
    let text: String
    let style: ToastStyle
}

@MainActor
final class ToastManager: ObservableObject {
    @Published var current: ToastMessage?
    private var dismissTask: Task<Void, Never>?

    func show(_ text: String, style: ToastStyle = .info, duration: Duration = .seconds(3.2)) {
        dismissTask?.cancel()

        switch style {
        case .success: Haptics.success()
        case .error: Haptics.error()
        case .warning: Haptics.warning()
        case .info: Haptics.light()
        }

        withAnimation(.spring(response: 0.32, dampingFraction: 0.82)) {
            current = ToastMessage(text: text, style: style)
        }

        dismissTask = Task { [weak self] in
            try? await Task.sleep(for: duration)
            guard !Task.isCancelled else { return }
            withAnimation(.easeOut(duration: 0.22)) {
                self?.current = nil
            }
        }
    }
}
