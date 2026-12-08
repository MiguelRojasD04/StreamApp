import SwiftUI

struct ToastBannerView: View {
    let message: ToastMessage
    let onDismiss: () -> Void
    let onAction: (() -> Void)?

    @State private var dragOffsetY: CGFloat = 0

    var body: some View {
        VStack(spacing: 5) {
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

                Spacer(minLength: 4)

                if let actionTitle = message.actionTitle, let onAction {
                    Button {
                        onAction()
                    } label: {
                        Text(actionTitle)
                            .font(.system(size: 12, weight: .bold, design: .rounded))
                            .foregroundStyle(.white)
                            .padding(.horizontal, 10)
                            .padding(.vertical, 5)
                            .background(message.style.tint, in: Capsule())
                    }
                    .buttonStyle(AppleScaleButtonStyle(pressedScale: 0.94))
                }
            }

            // Indicador discreto de que el aviso se puede deslizar hacia arriba
            Capsule()
                .fill(Color.white.opacity(0.26))
                .frame(width: 30, height: 3)
        }
        .padding(.horizontal, 14)
        .padding(.top, 11)
        .padding(.bottom, 7)
        .liquidGlassCapsule()
        .shadow(color: .black.opacity(0.45), radius: 18, y: 8)
        .padding(.horizontal, 16)
        .offset(y: dragOffsetY)
        .opacity(max(0.2, 1.0 - Double(abs(min(0, dragOffsetY))) / 90.0))
        .gesture(
            DragGesture(minimumDistance: 6)
                .onChanged { value in
                    // Permite arrastrar libremente hacia arriba y aplica ligera resistencia hacia abajo
                    if value.translation.height < 0 {
                        dragOffsetY = value.translation.height
                    } else {
                        dragOffsetY = value.translation.height * 0.18
                    }
                }
                .onEnded { value in
                    if value.translation.height < -24 || value.predictedEndTranslation.height < -48 {
                        Haptics.light()
                        onDismiss()
                    } else {
                        withAnimation(.spring(response: 0.28, dampingFraction: 0.78)) {
                            dragOffsetY = 0
                        }
                    }
                }
        )
        .onTapGesture {
            if message.actionTitle == nil {
                Haptics.light()
                onDismiss()
            }
        }
    }
}
