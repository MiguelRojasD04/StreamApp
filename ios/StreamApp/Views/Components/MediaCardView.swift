import SwiftUI

struct MediaCardView: View {
    let item: MediaSearchItem

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            ZStack {
                AsyncPosterView(urlString: item.posterUrl, mediaType: item.mediaType)

                // Viñeta cinematográfica sutil arriba y abajo
                VStack(spacing: 0) {
                    LinearGradient(
                        colors: [.black.opacity(0.45), .clear],
                        startPoint: .top,
                        endPoint: .bottom
                    )
                    .frame(height: 44)
                    Spacer()
                    LinearGradient(
                        colors: [.clear, .black.opacity(0.84)],
                        startPoint: .top,
                        endPoint: .bottom
                    )
                    .frame(height: 58)
                }

                // Badges limpios sin colisionar en pantallas de 375pt–390pt (iPhone SE / 13 mini / 13)
                VStack(alignment: .leading) {
                    HStack {
                        Spacer(minLength: 0)
                        MediaStatusPill(
                            availability: item.availability,
                            label: item.availabilityLabel
                        )
                    }

                    Spacer()

                    HStack(spacing: 6) {
                        if let rating = item.rating {
                            HStack(spacing: 3) {
                                Image(systemName: "star.fill")
                                    .font(.system(size: 9, weight: .bold))
                                    .foregroundStyle(.yellow)
                                Text(String(format: "%.1f", rating))
                                    .font(.system(size: 10.5, weight: .bold, design: .rounded))
                                    .monospacedDigit()
                                    .foregroundStyle(.white)
                            }
                            .padding(.horizontal, 7)
                            .padding(.vertical, 3)
                            .background(Color(red: 0.09, green: 0.09, blue: 0.11).opacity(0.86), in: Capsule())
                            .overlay(
                                Capsule().strokeBorder(Color.white.opacity(0.16), lineWidth: 0.6)
                            )
                            .transaction { $0.animation = nil }
                        }
                        Spacer(minLength: 0)
                    }
                }
                .padding(8)
            }
            .aspectRatio(2.0 / 3.0, contentMode: .fit)
            .clipped()

            VStack(alignment: .leading, spacing: 4) {
                Text(item.title)
                    .font(.system(.subheadline, design: .default).weight(.semibold))
                    .foregroundStyle(.white)
                    .lineLimit(1)
                    .truncationMode(.tail)

                HStack(spacing: 4) {
                    Text([item.mediaType.displayLabel, item.year].compactMap { $0 }.joined(separator: " · "))
                        .font(.system(size: 11, weight: .medium, design: .rounded))
                        .foregroundStyle(.secondary)
                        .lineLimit(1)

                    Spacer(minLength: 2)

                    Image(systemName: item.availability == .unavailable ? "plus.circle.fill" : "chevron.right")
                        .font(.system(size: item.availability == .unavailable ? 13 : 10, weight: .bold))
                        .foregroundStyle(item.availability == .unavailable ? AppleTheme.blue : .secondary)
                }
            }
            .padding(.horizontal, 10)
            .padding(.vertical, 9)
        }
        .frame(maxWidth: .infinity)
        .appleCard(cornerRadius: 18)
        .shadow(color: .black.opacity(0.35), radius: 10, y: 5)
    }
}
