import SwiftUI

struct MediaStatusPill: View {
    let availability: MediaAvailability
    let label: String

    private var foregroundColor: Color {
        switch availability {
        case .available: return Color(red: 0.32, green: 0.90, blue: 0.48)
        case .partiallyAvailable: return Color(red: 0.44, green: 0.74, blue: 1.0)
        case .processing, .pending: return Color(red: 1.0, green: 0.72, blue: 0.26)
        case .unavailable: return Color.white.opacity(0.92)
        }
    }

    private var dotColor: Color {
        switch availability {
        case .available: return AppleTheme.green
        case .partiallyAvailable: return AppleTheme.blue
        case .processing, .pending: return AppleTheme.orange
        case .unavailable: return Color.white.opacity(0.55)
        }
    }

    private var backgroundColor: Color {
        switch availability {
        case .available: return Color(red: 0.08, green: 0.22, blue: 0.13).opacity(0.92)
        case .partiallyAvailable: return Color(red: 0.07, green: 0.17, blue: 0.30).opacity(0.92)
        case .processing, .pending: return Color(red: 0.28, green: 0.18, blue: 0.06).opacity(0.92)
        case .unavailable: return Color(red: 0.09, green: 0.09, blue: 0.11).opacity(0.86)
        }
    }

    private var borderColor: Color {
        switch availability {
        case .available: return foregroundColor.opacity(0.40)
        case .partiallyAvailable: return foregroundColor.opacity(0.40)
        case .processing, .pending: return foregroundColor.opacity(0.42)
        case .unavailable: return Color.white.opacity(0.18)
        }
    }

    var body: some View {
        HStack(spacing: 4) {
            Circle()
                .fill(dotColor)
                .frame(width: 5, height: 5)
            Text(label)
                .font(.system(size: 10.5, weight: .semibold, design: .rounded))
                .foregroundStyle(foregroundColor)
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 4)
        .background(backgroundColor, in: Capsule())
        .overlay(
            Capsule()
                .strokeBorder(borderColor, lineWidth: 0.65)
        )
        .lineLimit(1)
        .fixedSize()
        .transaction { $0.animation = nil }
    }
}

struct DownloadStatePill: View {
    let state: DownloadState
    let label: String

    private var foregroundColor: Color {
        switch state {
        case .downloading: return Color(red: 0.44, green: 0.75, blue: 1.0)
        case .importing, .seeding: return Color(red: 0.32, green: 0.90, blue: 0.48)
        case .warning: return Color(red: 1.0, green: 0.72, blue: 0.26)
        case .error: return Color(red: 1.0, green: 0.43, blue: 0.40)
        case .paused, .queued, .stalled, .unknown: return Color.white.opacity(0.76)
        }
    }

    private var backgroundColor: Color {
        switch state {
        case .downloading: return AppleTheme.blue.opacity(0.18)
        case .importing, .seeding: return AppleTheme.green.opacity(0.18)
        case .warning: return AppleTheme.orange.opacity(0.18)
        case .error: return AppleTheme.red.opacity(0.18)
        case .paused, .queued, .stalled, .unknown: return Color.white.opacity(0.09)
        }
    }

    var body: some View {
        Text(label)
            .font(.system(size: 11, weight: .semibold, design: .rounded))
            .foregroundStyle(foregroundColor)
            .padding(.horizontal, 9)
            .padding(.vertical, 4)
            .background(backgroundColor, in: Capsule())
            .overlay(
                Capsule()
                    .strokeBorder(foregroundColor.opacity(0.32), lineWidth: 0.6)
            )
            .lineLimit(1)
    }
}
