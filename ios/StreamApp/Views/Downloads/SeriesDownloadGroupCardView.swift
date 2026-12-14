import SwiftUI

struct SeriesDownloadGroupCardView: View {
    let group: SeriesDownloadGroup
    let isExpanded: Bool
    let expandedAlertIDs: Set<String>
    let importingItemIDs: Set<String>
    let onToggleExpand: () -> Void
    let onToggleAlert: (String) -> Void
    let onForceImportEpisode: (DownloadItem) -> Void
    let onCancelEpisode: (DownloadItem) -> Void
    let onCancelAll: () -> Void

    private var accentColor: Color {
        switch group.aggregateState {
        case .downloading: return AppleTheme.blue
        case .importing, .seeding: return AppleTheme.green
        case .warning: return AppleTheme.orange
        case .error: return AppleTheme.red
        case .paused, .queued, .stalled, .unknown: return .gray
        }
    }

    private var cardBorderTint: Color? {
        if group.hasError { return AppleTheme.red }
        if group.hasWarning { return AppleTheme.orange }
        return nil
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 13) {
            // Cabecera táctil para desplegar/plegar los capítulos de la serie
            Button(action: onToggleExpand) {
                HStack(alignment: .top, spacing: 11) {
                    ZStack {
                        RoundedRectangle(cornerRadius: 11, style: .continuous)
                            .fill(AppleTheme.blue.opacity(0.16))
                            .frame(width: 38, height: 38)
                            .overlay(
                                RoundedRectangle(cornerRadius: 11, style: .continuous)
                                    .strokeBorder(AppleTheme.blue.opacity(0.28), lineWidth: 0.6)
                            )
                        Image(systemName: "tv.fill")
                            .font(.system(size: 16, weight: .semibold))
                            .foregroundStyle(AppleTheme.blue)
                    }

                    VStack(alignment: .leading, spacing: 4) {
                        Text(group.seriesTitle)
                            .font(.system(.subheadline, design: .default).weight(.bold))
                            .foregroundStyle(.white)
                            .lineLimit(2)
                            .multilineTextAlignment(.leading)

                        HStack(spacing: 6) {
                            Label(
                                "\(group.totalEpisodeCount) capítulos",
                                systemImage: "square.stack.fill"
                            )
                            .font(.system(size: 11, weight: .semibold, design: .rounded))
                            .foregroundStyle(AppleTheme.cyan)

                            if group.alertCount > 0 {
                                Label(
                                    group.alertCount == 1 ? "1 aviso" : "\(group.alertCount) avisos",
                                    systemImage: "exclamationmark.triangle.fill"
                                )
                                .font(.system(size: 10.5, weight: .semibold, design: .rounded))
                                .foregroundStyle(group.hasError ? AppleTheme.red : AppleTheme.orange)
                            }
                        }
                    }

                    Spacer(minLength: 6)

                    VStack(alignment: .trailing, spacing: 6) {
                        DownloadStatePill(
                            state: group.aggregateState,
                            label: group.aggregateStateLabel
                        )
                        HStack(spacing: 4) {
                            Text(isExpanded ? "Ocultar" : "Ver lista")
                                .font(.system(size: 10.5, weight: .semibold, design: .rounded))
                                .foregroundStyle(.secondary)
                            Image(systemName: "chevron.down")
                                .font(.system(size: 10, weight: .bold))
                                .foregroundStyle(.secondary)
                                .rotationEffect(.degrees(isExpanded ? 180 : 0))
                        }
                    }
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)

            // Metadatos agregados: calidades + idiomas + fuente
            HStack(spacing: 6) {
                ForEach(group.uniqueQualities.prefix(2), id: \.self) { quality in
                    Text(quality)
                        .font(.system(size: 11, weight: .semibold, design: .rounded))
                        .foregroundStyle(Color(red: 0.56, green: 0.80, blue: 1.0))
                        .padding(.horizontal, 8.5)
                        .padding(.vertical, 3.5)
                        .background(AppleTheme.blue.opacity(0.16), in: Capsule())
                }

                ForEach(group.uniqueLanguages.prefix(2), id: \.self) { lang in
                    Text(lang)
                        .font(.system(size: 11, weight: .medium, design: .rounded))
                        .foregroundStyle(.white.opacity(0.84))
                        .padding(.horizontal, 8)
                        .padding(.vertical, 3.5)
                        .background(Color.white.opacity(0.08), in: Capsule())
                }

                Spacer(minLength: 4)

                Text("SONARR")
                    .font(.system(size: 9.5, weight: .bold, design: .rounded))
                    .tracking(0.5)
                    .foregroundStyle(.tertiary)
            }

            // Progreso combinado de todos los capítulos de la serie
            VStack(spacing: 7) {
                GeometryReader { geo in
                    let pct = CGFloat(min(100, max(0, group.progress)) / 100.0)
                    ZStack(alignment: .leading) {
                        Capsule()
                            .fill(Color.white.opacity(0.09))
                        Capsule()
                            .fill(
                                LinearGradient(
                                    colors: group.aggregateState == .downloading
                                        ? [AppleTheme.blue, AppleTheme.cyan]
                                        : [accentColor, accentColor.opacity(0.75)],
                                    startPoint: .leading,
                                    endPoint: .trailing
                                )
                            )
                            .frame(width: max(0, geo.size.width * pct))
                            .shadow(
                                color: group.aggregateState == .downloading ? AppleTheme.blue.opacity(0.45) : .clear,
                                radius: 6,
                                y: 0
                            )
                            .animation(.easeOut(duration: 0.45), value: group.progress)
                    }
                }
                .frame(height: 8)

                HStack {
                    Text(String(format: "%.1f%%", group.progress))
                        .font(.system(.caption, design: .rounded).weight(.bold))
                        .monospacedDigit()
                        .foregroundStyle(.white)
                    Spacer()
                    Text(group.sizeHuman)
                        .font(.system(.caption, design: .rounded).weight(.medium))
                        .monospacedDigit()
                        .foregroundStyle(.secondary)
                }
            }

            Divider().overlay(Color.white.opacity(0.08))

            // Velocidad agregada + ETA + Cancelar todos
            HStack {
                HStack(spacing: 7) {
                    Label(group.totalSpeedHuman, systemImage: "arrow.down")
                        .font(.system(.caption, design: .rounded).weight(.bold))
                        .monospacedDigit()
                        .foregroundStyle(group.totalSpeedBps > 0 ? AppleTheme.cyan : .secondary)

                    Text("·")
                        .foregroundStyle(.tertiary)

                    Text("ETA \(group.etaHuman)")
                        .font(.system(.caption, design: .rounded).weight(.medium))
                        .monospacedDigit()
                        .foregroundStyle(.secondary)
                }

                Spacer(minLength: 6)

                Button {
                    Haptics.medium()
                    onCancelAll()
                } label: {
                    Label("Cancelar todos", systemImage: "trash")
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

            // Lista desplegable de capítulos individuales
            if isExpanded {
                VStack(spacing: 0) {
                    ForEach(Array(group.items.enumerated()), id: \.element.id) { index, ep in
                        episodeRow(ep)

                        if index < group.items.count - 1 {
                            Divider()
                                .overlay(Color.white.opacity(0.07))
                                .padding(.horizontal, 10)
                        }
                    }
                }
                .background(Color.black.opacity(0.38), in: RoundedRectangle(cornerRadius: 16, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: 16, style: .continuous)
                        .strokeBorder(Color.white.opacity(0.08), lineWidth: 0.6)
                )
                .transition(.opacity.combined(with: .move(edge: .top)))
            }
        }
        .padding(15)
        .appleCard(cornerRadius: 22, borderTint: cardBorderTint)
        .shadow(color: .black.opacity(0.35), radius: 12, y: 6)
    }

    @ViewBuilder
    private func episodeRow(_ ep: DownloadItem) -> some View {
        let epAccent: Color = {
            switch ep.state {
            case .downloading: return AppleTheme.blue
            case .importing, .seeding: return AppleTheme.green
            case .warning: return AppleTheme.orange
            case .error: return AppleTheme.red
            case .paused, .queued, .stalled, .unknown: return .gray
            }
        }()
        let isAlertExpanded = expandedAlertIDs.contains(ep.id)
        let isEpisodeImporting = importingItemIDs.contains(ep.id)

        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .center, spacing: 8) {
                Text(ep.resolvedEpisodeCode)
                    .font(.system(size: 11, weight: .bold, design: .rounded))
                    .monospacedDigit()
                    .foregroundStyle(.white)
                    .padding(.horizontal, 7.5)
                    .padding(.vertical, 3.5)
                    .background(epAccent.opacity(0.22), in: RoundedRectangle(cornerRadius: 7, style: .continuous))

                VStack(alignment: .leading, spacing: 1) {
                    Text(ep.subtitle ?? ep.quality)
                        .font(.system(.caption, design: .default).weight(.medium))
                        .foregroundStyle(.white.opacity(0.90))
                        .lineLimit(1)

                    HStack(spacing: 5) {
                        Text(ep.stateLabel)
                            .foregroundStyle(epAccent)
                        if ep.downloadSpeedBps > 0 {
                            Text("·")
                                .foregroundStyle(.tertiary)
                            Text(ep.downloadSpeedHuman)
                                .foregroundStyle(AppleTheme.cyan)
                        }
                        Text("·")
                            .foregroundStyle(.tertiary)
                        Text(String(format: "%.0f%%", ep.progress))
                            .foregroundStyle(.secondary)
                    }
                    .font(.system(size: 10.5, weight: .semibold, design: .rounded))
                    .monospacedDigit()
                    .lineLimit(1)
                }

                Spacer(minLength: 4)

                if ep.isForceImportAvailable {
                    Button {
                        Haptics.medium()
                        onForceImportEpisode(ep)
                    } label: {
                        if isEpisodeImporting {
                            ProgressView()
                                .controlSize(.mini)
                                .tint(AppleTheme.green)
                                .frame(width: 28, height: 28)
                                .background(AppleTheme.green.opacity(0.16), in: Circle())
                        } else {
                            Image(systemName: "square.and.arrow.down.on.square.fill")
                                .font(.system(size: 12, weight: .semibold))
                                .foregroundStyle(AppleTheme.green)
                                .frame(width: 28, height: 28)
                                .background(AppleTheme.green.opacity(0.16), in: Circle())
                        }
                    }
                    .buttonStyle(AppleScaleButtonStyle(pressedScale: 0.90))
                    .disabled(isEpisodeImporting)
                }

                if ep.hasAlert {
                    Button {
                        onToggleAlert(ep.id)
                    } label: {
                        Image(systemName: "exclamationmark.triangle.fill")
                            .font(.system(size: 13, weight: .semibold))
                            .foregroundStyle(ep.alertLevel == "error" ? AppleTheme.red : AppleTheme.orange)
                            .frame(width: 28, height: 28)
                            .background(
                                (ep.alertLevel == "error" ? AppleTheme.red : AppleTheme.orange).opacity(0.16),
                                in: Circle()
                            )
                    }
                    .buttonStyle(.plain)
                }

                Button {
                    Haptics.medium()
                    onCancelEpisode(ep)
                } label: {
                    Image(systemName: "trash")
                        .font(.system(size: 12, weight: .semibold))
                        .foregroundStyle(AppleTheme.red)
                        .frame(width: 28, height: 28)
                        .background(AppleTheme.red.opacity(0.14), in: Circle())
                }
                .buttonStyle(AppleScaleButtonStyle(pressedScale: 0.90))
            }

            // Mini barra de progreso por episodio
            GeometryReader { geo in
                let pct = CGFloat(min(100, max(0, ep.progress)) / 100.0)
                ZStack(alignment: .leading) {
                    Capsule().fill(Color.white.opacity(0.08))
                    Capsule()
                        .fill(epAccent)
                        .frame(width: max(0, geo.size.width * pct))
                        .animation(.easeOut(duration: 0.4), value: ep.progress)
                }
            }
            .frame(height: 4)

            if ep.hasAlert && isAlertExpanded {
                VStack(alignment: .leading, spacing: 6) {
                    ForEach(ep.alertMessages, id: \.self) { msg in
                        Text("• \(msg)")
                            .font(.caption2)
                            .foregroundStyle(ep.alertLevel == "error" ? AppleTheme.red : AppleTheme.orange)
                            .fixedSize(horizontal: false, vertical: true)
                    }

                    if ep.isForceImportAvailable {
                        Button {
                            Haptics.medium()
                            onForceImportEpisode(ep)
                        } label: {
                            HStack(spacing: 6) {
                                if isEpisodeImporting {
                                    ProgressView().tint(.white).controlSize(.mini)
                                    Text("Importando...")
                                } else {
                                    Image(systemName: "square.and.arrow.down.on.square.fill")
                                    Text("Forzar importación")
                                }
                            }
                            .font(.system(size: 11, weight: .bold, design: .rounded))
                            .foregroundStyle(.white)
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 7)
                            .background(AppleTheme.green.opacity(0.85), in: Capsule())
                        }
                        .buttonStyle(AppleScaleButtonStyle(pressedScale: 0.96))
                        .disabled(isEpisodeImporting)
                        .padding(.top, 2)
                    }
                }
                .padding(8)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(Color.black.opacity(0.45), in: RoundedRectangle(cornerRadius: 8, style: .continuous))
            }
        }
        .padding(.horizontal, 11)
        .padding(.vertical, 10)
    }
}
