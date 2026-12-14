import SwiftUI

struct DownloadCardView: View {
    let item: DownloadItem
    let isAlertExpanded: Bool
    let isForceImporting: Bool
    let onToggleAlert: () -> Void
    let onForceImportTap: () -> Void
    let onCancelTap: () -> Void

    private var accentColor: Color {
        switch item.state {
        case .downloading: return AppleTheme.blue
        case .importing, .seeding: return AppleTheme.green
        case .warning: return AppleTheme.orange
        case .error: return AppleTheme.red
        case .paused, .queued, .stalled, .unknown: return .gray
        }
    }

    private var cardBorderTint: Color? {
        if item.alertLevel == "error" { return AppleTheme.red }
        if item.alertLevel == "warning" { return AppleTheme.orange }
        return nil
    }

    private var iconTint: Color {
        switch item.mediaType {
        case .movie: return AppleTheme.orange
        case .tv: return AppleTheme.blue
        case .other: return .gray
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 13) {
            // Cabecera: icono circular + título limpio + pill de estado
            HStack(alignment: .top, spacing: 11) {
                ZStack {
                    RoundedRectangle(cornerRadius: 11, style: .continuous)
                        .fill(iconTint.opacity(0.16))
                        .frame(width: 38, height: 38)
                        .overlay(
                            RoundedRectangle(cornerRadius: 11, style: .continuous)
                                .strokeBorder(iconTint.opacity(0.28), lineWidth: 0.6)
                        )
                    Image(systemName: item.mediaType.systemImage)
                        .font(.system(size: 16, weight: .semibold))
                        .foregroundStyle(iconTint)
                }

                VStack(alignment: .leading, spacing: 3) {
                    Text(item.title)
                        .font(.system(.subheadline, design: .default).weight(.semibold))
                        .foregroundStyle(.white)
                        .lineLimit(2)

                    if let subtitle = item.subtitle, !subtitle.isEmpty {
                        Text(subtitle)
                            .font(.caption2)
                            .foregroundStyle(.secondary)
                            .lineLimit(1)
                    }
                }

                Spacer(minLength: 6)

                DownloadStatePill(state: item.state, label: item.stateLabel)
            }

            // Metadatos: Calidad + Idiomas + Fuente
            HStack(spacing: 6) {
                Text(item.quality)
                    .font(.system(size: 11, weight: .semibold, design: .rounded))
                    .foregroundStyle(Color(red: 0.56, green: 0.80, blue: 1.0))
                    .padding(.horizontal, 8.5)
                    .padding(.vertical, 3.5)
                    .background(AppleTheme.blue.opacity(0.16), in: Capsule())

                ForEach(item.languages.isEmpty ? ["Sin idioma"] : item.languages, id: \.self) { lang in
                    Text(lang)
                        .font(.system(size: 11, weight: .medium, design: .rounded))
                        .foregroundStyle(.white.opacity(0.84))
                        .padding(.horizontal, 8)
                        .padding(.vertical, 3.5)
                        .background(Color.white.opacity(0.08), in: Capsule())
                }

                Spacer(minLength: 4)

                Text(item.source.displayName.uppercased())
                    .font(.system(size: 9.5, weight: .bold, design: .rounded))
                    .tracking(0.5)
                    .foregroundStyle(.tertiary)
            }

            // Barra de progreso luminosa + porcentaje SF Pro Rounded + tamaño
            VStack(spacing: 7) {
                GeometryReader { geo in
                    let pct = CGFloat(min(100, max(0, item.progress)) / 100.0)
                    ZStack(alignment: .leading) {
                        Capsule()
                            .fill(Color.white.opacity(0.09))
                        Capsule()
                            .fill(
                                LinearGradient(
                                    colors: item.state == .downloading
                                        ? [AppleTheme.blue, AppleTheme.cyan]
                                        : [accentColor, accentColor.opacity(0.75)],
                                    startPoint: .leading,
                                    endPoint: .trailing
                                )
                            )
                            .frame(width: max(0, geo.size.width * pct))
                            .shadow(
                                color: item.state == .downloading ? AppleTheme.blue.opacity(0.45) : .clear,
                                radius: 6,
                                y: 0
                            )
                            .animation(.easeOut(duration: 0.45), value: item.progress)
                    }
                }
                .frame(height: 8)

                HStack {
                    Text(String(format: "%.1f%%", item.progress))
                        .font(.system(.caption, design: .rounded).weight(.bold))
                        .monospacedDigit()
                        .foregroundStyle(.white)
                    Spacer()
                    Text(item.sizeHuman)
                        .font(.system(.caption, design: .rounded).weight(.medium))
                        .monospacedDigit()
                        .foregroundStyle(.secondary)
                }
            }

            Divider().overlay(Color.white.opacity(0.08))

            // Velocidad en vivo + ETA + Botón Cancelar táctil
            HStack {
                HStack(spacing: 7) {
                    Label(item.downloadSpeedHuman, systemImage: "arrow.down")
                        .font(.system(.caption, design: .rounded).weight(.bold))
                        .monospacedDigit()
                        .foregroundStyle(item.downloadSpeedBps > 0 ? AppleTheme.cyan : .secondary)

                    Text("·")
                        .foregroundStyle(.tertiary)

                    Text("ETA \(item.etaHuman)")
                        .font(.system(.caption, design: .rounded).weight(.medium))
                        .monospacedDigit()
                        .foregroundStyle(.secondary)
                }

                Spacer()

                Button {
                    Haptics.medium()
                    onCancelTap()
                } label: {
                    Label("Cancelar", systemImage: "trash")
                        .font(.system(.caption, design: .rounded).weight(.semibold))
                        .foregroundStyle(AppleTheme.red)
                        .padding(.horizontal, 11)
                        .padding(.vertical, 6)
                        .background(AppleTheme.red.opacity(0.14), in: Capsule())
                        .overlay(
                            Capsule()
                                .strokeBorder(AppleTheme.red.opacity(0.28), lineWidth: 0.6)
                        )
                }
                .buttonStyle(AppleScaleButtonStyle(pressedScale: 0.94))
            }

            // Badge desplegable de alertas (warning / error)
            if item.hasAlert {
                let isErr = item.alertLevel == "error"
                let tint: Color = isErr ? AppleTheme.red : AppleTheme.orange

                VStack(alignment: .leading, spacing: 8) {
                    Button(action: onToggleAlert) {
                        HStack {
                            Image(systemName: "exclamationmark.triangle.fill")
                            Text(
                                isErr
                                    ? "Error reportado (\(item.alertMessages.count))"
                                    : "Aviso de importación (\(item.alertMessages.count))"
                            )
                            Spacer()
                            Image(systemName: isAlertExpanded ? "chevron.up" : "chevron.down")
                                .font(.caption2.weight(.bold))
                        }
                        .font(.system(.caption, design: .rounded).weight(.semibold))
                        .foregroundStyle(tint)
                        .padding(.horizontal, 11)
                        .padding(.vertical, 8.5)
                        .background(tint.opacity(0.14), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                        .overlay(
                            RoundedRectangle(cornerRadius: 12, style: .continuous)
                                .strokeBorder(tint.opacity(0.32), lineWidth: 0.6)
                        )
                    }
                    .buttonStyle(AppleScaleButtonStyle(pressedScale: 0.98))

                    if isAlertExpanded {
                        VStack(alignment: .leading, spacing: 5) {
                            ForEach(item.alertMessages, id: \.self) { msg in
                                Text("• \(msg)")
                                    .font(.caption)
                                    .foregroundStyle(.white.opacity(0.86))
                                    .lineSpacing(2)
                            }
                        }
                        .padding(11)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(Color.black.opacity(0.45), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                    }
                }
            }

            if item.isForceImportAvailable {
                Button {
                    Haptics.medium()
                    onForceImportTap()
                } label: {
                    HStack(spacing: 7) {
                        if isForceImporting {
                            ProgressView().tint(.white).controlSize(.small)
                            Text("Forzando importación en \(item.source.displayName)...")
                        } else {
                            Image(systemName: "square.and.arrow.down.on.square.fill")
                            Text("Forzar importación")
                        }
                    }
                    .font(.system(.caption, design: .rounded).weight(.bold))
                    .foregroundStyle(.white)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 10)
                    .background(
                        LinearGradient(
                            colors: [AppleTheme.green.opacity(0.90), AppleTheme.orange.opacity(0.85)],
                            startPoint: .leading,
                            endPoint: .trailing
                        ),
                        in: Capsule()
                    )
                    .overlay(
                        Capsule().strokeBorder(Color.white.opacity(0.22), lineWidth: 0.6)
                    )
                }
                .buttonStyle(AppleScaleButtonStyle(pressedScale: 0.96))
                .disabled(isForceImporting)
            }
        }
        .padding(15)
        .appleCard(cornerRadius: 22, borderTint: cardBorderTint)
        .shadow(color: .black.opacity(0.35), radius: 12, y: 6)
    }
}
