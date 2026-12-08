import SwiftUI

struct MediaCardView: View {
    let item: MediaSearchItem

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            ZStack {
                AsyncPosterView(urlString: item.posterUrl, mediaType: item.mediaType)
                    .aspectRatio(2.0 / 3.0, contentMode: .fill)

                // Viñeta cinematográfica inferior estilo Apple TV+
                VStack {
                    LinearGradient(
                        colors: [.black.opacity(0.45), .clear],
                        startPoint: .top,
                        endPoint: .bottom
                    )
                    .frame(height: 52)
                    Spacer()
                    LinearGradient(
                        colors: [.clear, .black.opacity(0.82)],
                        startPoint: .top,
                        endPoint: .bottom
                    )
                    .frame(height: 64)
                }

                VStack(alignment: .leading) {
                    HStack(alignment: .top, spacing: 6) {
                        Text(item.mediaType.displayLabel)
                            .font(.system(size: 10, weight: .semibold, design: .rounded))
                            .foregroundStyle(.white.opacity(0.95))
                            .padding(.horizontal, 7)
                            .padding(.vertical, 3.5)
                            .background(.ultraThinMaterial, in: Capsule())

                        Spacer(minLength: 4)

                        MediaStatusPill(
                            availability: item.availability,
                            label: item.availabilityLabel
                        )
                    }

                    Spacer()

                    if let rating = item.rating {
                        HStack(spacing: 3) {
                            Image(systemName: "star.fill")
                                .font(.system(size: 9.5, weight: .bold))
                                .foregroundStyle(.yellow)
                            Text(String(format: "%.1f", rating))
                                .font(.system(size: 11, weight: .bold, design: .rounded))
                                .monospacedDigit()
                                .foregroundStyle(.white)
                        }
                        .padding(.horizontal, 8)
                        .padding(.vertical, 3.5)
                        .background(.ultraThinMaterial, in: Capsule())
                    }
                }
                .padding(9)
            }
            .aspectRatio(2.0 / 3.0, contentMode: .fit)
            .clipped()

            VStack(alignment: .leading, spacing: 5) {
                Text(item.title)
                    .font(.system(.subheadline, design: .default).weight(.semibold))
                    .foregroundStyle(.white)
                    .lineLimit(2)
                    .multilineTextAlignment(.leading)

                HStack(spacing: 4) {
                    Text(item.year ?? "—")
                        .font(.system(.caption, design: .rounded).weight(.medium))
                        .foregroundStyle(.secondary)

                    Spacer()

                    HStack(spacing: 2) {
                        Text(item.availability == .unavailable ? "Solicitar" : "Detalle")
                        Image(systemName: "chevron.right")
                            .font(.system(size: 9, weight: .bold))
                    }
                    .font(.system(.caption, design: .rounded).weight(.semibold))
                    .foregroundStyle(item.availability == .unavailable ? AppleTheme.blue : .secondary)
                }
            }
            .padding(.horizontal, 11)
            .padding(.vertical, 10)
        }
        .appleCard(cornerRadius: 20)
        .shadow(color: .black.opacity(0.38), radius: 12, y: 6)
    }
}
