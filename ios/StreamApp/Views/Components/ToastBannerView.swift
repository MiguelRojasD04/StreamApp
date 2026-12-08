import SwiftUI

struct ToastBannerView: View {
    let message: ToastMessage

    var body: some View {
        HStack(spacing: 10) {
            ZStack {
                Circle()
                    .fill(message.style.tint.opacity(0.22))
                    .frame(width: 28, height: 28)
                Image(systemName: message.style.icon)
                    .font(.system(size: 14, weight: .semibold))
                    .foregroundStyle(message.style.tint)
            }

            Text(message.text)
                .font(.system(.subheadline, design: .default).weight(.medium))
                .foregroundStyle(.white)
                .multilineTextAlignment(.leading)
                .lineLimit(3)

            Spacer(minLength: 0)
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 11)
        .liquidGlassCapsule()
        .shadow(color: .black.opacity(0.45), radius: 18, y: 8)
        .padding(.horizontal, 16)
    }
}
