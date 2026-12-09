import SwiftUI

struct RequestCardView: View {
    let item: UserRequestItem

    private static let isoWithFrac: ISO8601DateFormatter = {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return formatter
    }()

    private static let isoBasic: ISO8601DateFormatter = {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        return formatter
    }()

    private static let relativeFormatter: RelativeDateTimeFormatter = {
        let formatter = RelativeDateTimeFormatter()
        formatter.locale = Locale(identifier: "es_ES")
        formatter.unitsStyle = .abbreviated
        return formatter
    }()

    private var relativeDateText: String? {
        guard let raw = item.createdAt else { return nil }
        let parsed = Self.isoWithFrac.date(from: raw) ?? Self.isoBasic.date(from: raw)
        guard let parsed else { return nil }
        return Self.relativeFormatter.localizedString(for: parsed, relativeTo: Date())
    }

    private var metadataLine: String {
        var parts: [String] = [item.mediaType.displayLabel]
        if let seasons = item.seasonsSummary {
            parts.append(seasons)
        } else if let year = item.year {
            parts.append(year)
        }
        return parts.joined(separator: " · ")
    }

    var body: some View {
        HStack(spacing: 13) {
            // Póster compacto acotado (60x90)
            AsyncPosterView(urlString: item.posterUrl, mediaType: item.mediaType)
                .frame(width: 60, height: 90)
                .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .strokeBorder(AppleTheme.specularBorder, lineWidth: 0.7)
                )

            VStack(alignment: .leading, spacing: 6) {
                HStack(alignment: .top, spacing: 8) {
                    Text(item.title)
                        .font(.system(.subheadline, design: .default).weight(.semibold))
                        .foregroundStyle(.white)
                        .lineLimit(2)
                        .multilineTextAlignment(.leading)

                    Spacer(minLength: 4)

                    statusBadge
                }

                HStack(spacing: 6) {
                    Text(metadataLine)
                        .font(.system(.caption, design: .rounded).weight(.medium))
                        .foregroundStyle(.secondary)
                        .lineLimit(1)

                    let is4k = item.is4k || item.resolvedQualityLabel.uppercased() == "4K"
                    Text(item.resolvedQualityLabel)
                        .font(.system(size: 10, weight: .bold, design: .rounded))
                        .foregroundStyle(is4k ? Color(red: 0.78, green: 0.68, blue: 1.0) : .white.opacity(0.75))
                        .padding(.horizontal, 6.5)
                        .padding(.vertical, 2)
                        .background(
                            is4k ? AppleTheme.indigo.opacity(0.24) : Color.white.opacity(0.09),
                            in: Capsule()
                        )
                        .overlay(
                            Capsule().strokeBorder(
                                is4k ? AppleTheme.indigo.opacity(0.45) : Color.white.opacity(0.12),
                                lineWidth: 0.5
                            )
                        )
                }

                if let reason = item.statusReason, !reason.isEmpty {
                    let tint = reasonTint(item.statusStage)
                    HStack(spacing: 5) {
                        Image(systemName: item.statusStage?.systemImage ?? "info.circle.fill")
                            .font(.system(size: 10.5, weight: .semibold))
                        Text(reason)
                            .font(.system(size: 11, weight: .semibold, design: .rounded))
                            .lineLimit(2)
                            .multilineTextAlignment(.leading)
                    }
                    .foregroundStyle(tint)
                    .padding(.horizontal, 8)
                    .padding(.vertical, 4)
                    .background(tint.opacity(0.14), in: RoundedRectangle(cornerRadius: 8, style: .continuous))
                }

                Spacer(minLength: 0)

                HStack(spacing: 8) {
                    if let rel = relativeDateText {
                        Label(rel, systemImage: "clock")
                            .font(.system(size: 11, weight: .medium, design: .rounded))
                            .foregroundStyle(.tertiary)
                            .lineLimit(1)
                    }

                    if let user = item.requestedBy, !user.isEmpty {
                        Text("·")
                            .foregroundStyle(.tertiary)
                        Text(user)
                            .font(.system(size: 11, weight: .medium, design: .rounded))
                            .foregroundStyle(.tertiary)
                            .lineLimit(1)
                    }

                    Spacer(minLength: 4)

                    Image(systemName: "chevron.right")
                        .font(.system(size: 10, weight: .bold))
                        .foregroundStyle(.tertiary)
                }
            }
            .frame(minHeight: 86)
        }
        .padding(12)
        .appleCard(cornerRadius: 20, borderTint: item.isDeclinedOrFailed ? AppleTheme.red : nil)
        .shadow(color: .black.opacity(0.32), radius: 10, y: 5)
    }

    private func reasonTint(_ stage: DiagnosticStage?) -> Color {
        switch stage {
        case .downloading: return AppleTheme.cyan
        case .importBlocked, .notInArr: return AppleTheme.red
        case .stalled, .missingRelease, .unmonitored, .pendingApproval: return AppleTheme.orange
        case .unreleased: return Color(red: 0.64, green: 0.66, blue: 1.0)
        case .waitingSync, .complete: return AppleTheme.green
        case .none: return AppleTheme.orange
        }
    }

    @ViewBuilder
    private var statusBadge: some View {
        if item.isDeclinedOrFailed {
            HStack(spacing: 4) {
                Circle()
                    .fill(AppleTheme.red)
                    .frame(width: 5, height: 5)
                Text(item.requestStatusLabel)
                    .font(.system(size: 10.5, weight: .semibold, design: .rounded))
                    .foregroundStyle(Color(red: 1.0, green: 0.45, blue: 0.42))
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 4)
            .background(AppleTheme.red.opacity(0.20), in: Capsule())
            .overlay(Capsule().strokeBorder(AppleTheme.red.opacity(0.35), lineWidth: 0.6))
        } else {
            MediaStatusPill(
                availability: item.availability,
                label: item.availabilityLabel
            )
        }
    }
}
