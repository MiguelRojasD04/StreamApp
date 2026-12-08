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
        case .success: return AppleTheme.green
        case .error: return AppleTheme.red
        case .warning: return AppleTheme.orange
        case .info: return AppleTheme.blue
        }
    }
}

struct ToastMessage: Identifiable, Equatable {
    let id = UUID()
    let text: String
    let style: ToastStyle
    let actionTitle: String?
    let actionTag: String?

    init(text: String, style: ToastStyle, actionTitle: String? = nil, actionTag: String? = nil) {
        self.text = text
        self.style = style
        self.actionTitle = actionTitle
        self.actionTag = actionTag
    }
}

@MainActor
final class ToastManager: ObservableObject {
    @Published var current: ToastMessage?
    @Published var pendingNavigationTab: AppTab?

    private var dismissTask: Task<Void, Never>?

    func show(
        _ text: String,
        style: ToastStyle = .info,
        duration: Duration = .seconds(3.5),
        actionTitle: String? = nil,
        actionTag: String? = nil
    ) {
        dismissTask?.cancel()

        switch style {
        case .success: Haptics.success()
        case .error: Haptics.error()
        case .warning: Haptics.warning()
        case .info: Haptics.light()
        }

        withAnimation(.spring(response: 0.32, dampingFraction: 0.82)) {
            current = ToastMessage(
                text: text,
                style: style,
                actionTitle: actionTitle,
                actionTag: actionTag
            )
        }

        dismissTask = Task { [weak self] in
            try? await Task.sleep(for: duration)
            guard !Task.isCancelled else { return }
            self?.dismiss()
        }
    }

    func dismiss() {
        dismissTask?.cancel()
        dismissTask = nil
        withAnimation(.spring(response: 0.28, dampingFraction: 0.88)) {
            current = nil
        }
    }

    func triggerAction(for message: ToastMessage) {
        if message.actionTag == "settings" {
            Haptics.selection()
            pendingNavigationTab = .settings
        }
        dismiss()
    }
}
