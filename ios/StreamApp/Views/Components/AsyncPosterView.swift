import SwiftUI

struct AsyncPosterView: View {
    let urlString: String?
    let mediaType: MediaType

    var body: some View {
        // Color.clear fija estrictamente los límites del contenedor para que `.scaledToFill()`
        // nunca ensanche el layout horizontal en ningún tamaño de iPhone.
        Color.clear
            .overlay {
                ZStack {
                    LinearGradient(
                        colors: [Color(white: 0.14), Color(white: 0.07)],
                        startPoint: .topLeading,
                        endPoint: .bottomTrailing
                    )

                    if let urlString, let url = URL(string: urlString) {
                        AsyncImage(url: url, transaction: Transaction(animation: .easeInOut(duration: 0.2))) { phase in
                            switch phase {
                            case .success(let image):
                                image
                                    .resizable()
                                    .scaledToFill()
                            case .failure:
                                placeholderIcon
                            case .empty:
                                ProgressView()
                                    .tint(.secondary)
                            @unknown default:
                                placeholderIcon
                            }
                        }
                    } else {
                        placeholderIcon
                    }
                }
            }
            .clipped()
    }

    private var placeholderIcon: some View {
        VStack(spacing: 6) {
            Image(systemName: mediaType.systemImage)
                .font(.title2)
                .foregroundStyle(.secondary)
            Text(mediaType.displayLabel)
                .font(.caption2)
                .foregroundStyle(.secondary)
        }
    }
}
