import SwiftUI

struct DeleteDownloadSheet: View {
    @Environment(\.dismiss) private var dismiss

    let item: DownloadItem
    let isDeleting: Bool
    let onConfirm: (_ removeFromClient: Bool, _ blocklist: Bool) async -> Bool

    @State private var removeFromClient: Bool = true
    @State private var blocklist: Bool = false

    var body: some View {
        VStack(alignment: .leading, spacing: 20) {
            // Cabecera destructiva estilo iOS 18
            HStack(alignment: .top, spacing: 12) {
                ZStack {
                    Circle()
                        .fill(AppleTheme.red.opacity(0.18))
                        .frame(width: 44, height: 44)
                    Image(systemName: "trash.fill")
                        .font(.system(size: 18, weight: .semibold))
                        .foregroundStyle(AppleTheme.red)
                }

                VStack(alignment: .leading, spacing: 4) {
                    Text("CANCELAR DESCARGA")
                        .font(.system(size: 10.5, weight: .bold, design: .rounded))
                        .tracking(0.6)
                        .foregroundStyle(AppleTheme.red)

                    Text(item.title)
                        .font(.system(.headline, design: .default).weight(.bold))
                        .foregroundStyle(.white)
                        .lineLimit(2)

                    if let release = item.releaseName ?? item.subtitle {
                        Text(release)
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            .lineLimit(2)
                    }
                }
            }

            // Switches agrupados estilo iOS
            VStack(spacing: 0) {
                Toggle(isOn: $removeFromClient) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Borrar archivos de qBittorrent")
                            .font(.subheadline.weight(.semibold))
                        Text("Elimina el torrent y los datos descargados del disco.")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                }
                .tint(AppleTheme.red)
                .padding(14)

                if item.canBlocklist {
                    Divider().overlay(Color.white.opacity(0.08))

                    Toggle(isOn: $blocklist) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Añadir a Blocklist")
                                .font(.subheadline.weight(.semibold))
                            Text("Evita que \(item.source.displayName) vuelva a descargar este release.")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                    }
                    .tint(AppleTheme.green)
                    .padding(14)
                }
            }
            .appleCard(cornerRadius: 20)

            Spacer(minLength: 0)

            // Acciones de confirmación en cápsula Liquid Glass
            HStack(spacing: 12) {
                Button {
                    Haptics.light()
                    dismiss()
                } label: {
                    Text("Volver")
                        .font(.system(.headline, design: .rounded).weight(.semibold))
                        .foregroundStyle(.white)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 14)
                        .liquidGlassCapsule(interactive: true)
                }
                .buttonStyle(AppleScaleButtonStyle())
                .disabled(isDeleting)

                Button(role: .destructive) {
                    Haptics.medium()
                    Task {
                        let ok = await onConfirm(removeFromClient, blocklist)
                        if ok { dismiss() }
                    }
                } label: {
                    HStack(spacing: 6) {
                        if isDeleting {
                            ProgressView().tint(.white)
                            Text("Borrando...")
                        } else {
                            Text("Eliminar")
                        }
                    }
                    .font(.system(.headline, design: .rounded).weight(.semibold))
                    .foregroundStyle(.white)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 14)
                    .liquidGlassCapsule(tint: AppleTheme.red, interactive: true)
                }
                .buttonStyle(AppleScaleButtonStyle())
                .shadow(color: AppleTheme.red.opacity(0.32), radius: 12, y: 5)
                .disabled(isDeleting)
            }
        }
        .padding(20)
        .background(Color.black)
        .presentationDetents([.medium])
        .presentationDragIndicator(.visible)
        .presentationCornerRadius(28)
    }
}
