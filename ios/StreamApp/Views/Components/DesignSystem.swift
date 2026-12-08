import SwiftUI

/// Sistema de diseño nativo Apple iOS 26 / iOS 27 (Liquid Glass + SF Pro / Rounded + profundidad OLED).
/// Usa `.glassEffect(...)` y `.tabBarMinimizeBehavior(...)` de forma nativa cuando se compila con SDK iOS 26+
/// y mantiene un fallback visual limpio con `.ultraThinMaterial` para iOS 17–18.
enum AppleTheme {
    // Superficies de contenido elevadas (reservando Liquid Glass para controles flotantes, según HIG de Apple)
    static let canvas = Color.black
    static let surface = Color(red: 0.105, green: 0.105, blue: 0.12)
    static let surfaceElevated = Color(red: 0.15, green: 0.15, blue: 0.175)
    static let hairlineTop = Color.white.opacity(0.18)
    static let hairlineBottom = Color.white.opacity(0.04)

    // Acentos semánticos nativos de Apple Dark Mode
    static let blue = Color(red: 0.04, green: 0.52, blue: 1.0)
    static let cyan = Color(red: 0.39, green: 0.82, blue: 1.0)
    static let green = Color(red: 0.19, green: 0.82, blue: 0.35)
    static let orange = Color(red: 1.0, green: 0.62, blue: 0.04)
    static let red = Color(red: 1.0, green: 0.27, blue: 0.23)
    static let indigo = Color(red: 0.37, green: 0.36, blue: 0.90)

    static var specularBorder: LinearGradient {
        LinearGradient(
            colors: [hairlineTop, hairlineBottom],
            startPoint: .top,
            endPoint: .bottom
        )
    }

    static func ambientBackdrop(tint: Color = blue) -> some View {
        ZStack(alignment: .top) {
            canvas.ignoresSafeArea()
            RadialGradient(
                colors: [tint.opacity(0.18), tint.opacity(0.05), .clear],
                center: .top,
                startRadius: 12,
                endRadius: 360
            )
            .ignoresSafeArea()
            .allowsHitTesting(false)
        }
    }
}

/// Estilo táctil Apple: respuesta elástica con muelle al pulsar tarjetas y botones.
struct AppleScaleButtonStyle: ButtonStyle {
    var pressedScale: CGFloat = 0.965

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .scaleEffect(configuration.isPressed ? pressedScale : 1.0)
            .opacity(configuration.isPressed ? 0.92 : 1.0)
            .animation(.spring(response: 0.26, dampingFraction: 0.74), value: configuration.isPressed)
    }
}

/// Modificador de tarjeta de contenido con esquinas continuas y borde especular.
struct AppleCardModifier: ViewModifier {
    var cornerRadius: CGFloat = 22
    var borderTint: Color? = nil

    func body(content: Content) -> some View {
        content
            .background(
                RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                    .fill(AppleTheme.surface)
            )
            .overlay(
                RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                    .strokeBorder(
                        borderTint != nil
                            ? AnyShapeStyle(borderTint!.opacity(0.45))
                            : AnyShapeStyle(AppleTheme.specularBorder),
                        lineWidth: 0.75
                    )
            )
    }
}

/// Liquid Glass nativo en cápsula (iOS 26 / iOS 27+) con fallback `.ultraThinMaterial`.
struct LiquidGlassCapsuleModifier: ViewModifier {
    var tint: Color? = nil
    var interactive: Bool = false

    func body(content: Content) -> some View {
        #if compiler(>=6.2)
        if #available(iOS 26.0, *) {
            if let tint {
                content
                    .glassEffect(
                        interactive
                            ? .regular.tint(tint).interactive()
                            : .regular.tint(tint),
                        in: .capsule
                    )
            } else {
                content
                    .glassEffect(
                        interactive ? .regular.interactive() : .regular,
                        in: .capsule
                    )
            }
        } else {
            fallbackView(content)
        }
        #else
        fallbackView(content)
        #endif
    }

    @ViewBuilder
    private func fallbackView(_ content: Content) -> some View {
        content
            .background(.ultraThinMaterial, in: Capsule())
            .background((tint ?? .clear).opacity(tint == nil ? 0 : 0.22), in: Capsule())
            .overlay(
                Capsule()
                    .strokeBorder(
                        tint != nil ? AnyShapeStyle(tint!.opacity(0.4)) : AnyShapeStyle(AppleTheme.specularBorder),
                        lineWidth: 0.75
                    )
            )
    }
}

/// Liquid Glass nativo en círculo para botones flotantes (ej. cerrar sheet, refrescar).
struct LiquidGlassCircleModifier: ViewModifier {
    var interactive: Bool = true

    func body(content: Content) -> some View {
        #if compiler(>=6.2)
        if #available(iOS 26.0, *) {
            content
                .glassEffect(interactive ? .regular.interactive() : .regular, in: .circle)
        } else {
            fallbackView(content)
        }
        #else
        fallbackView(content)
        #endif
    }

    @ViewBuilder
    private func fallbackView(_ content: Content) -> some View {
        content
            .background(.ultraThinMaterial, in: Circle())
            .overlay(
                Circle()
                    .strokeBorder(AppleTheme.specularBorder, lineWidth: 0.75)
            )
    }
}

/// Mantiene la barra de pestañas Liquid Glass siempre expandida y legible al hacer scroll (iOS 26 / iOS 27+).
struct LiquidTabBarBehaviorModifier: ViewModifier {
    func body(content: Content) -> some View {
        #if compiler(>=6.2)
        if #available(iOS 26.0, *) {
            content.tabBarMinimizeBehavior(.never)
        } else {
            content
        }
        #else
        content
        #endif
    }
}

/// Icono cuadrado redondeado con color de acento idéntico a la app Ajustes de iOS.
struct SettingsIconBadge: View {
    let systemName: String
    let color: Color

    var body: some View {
        ZStack {
            RoundedRectangle(cornerRadius: 7, style: .continuous)
                .fill(color.gradient)
                .frame(width: 28, height: 28)
            Image(systemName: systemName)
                .font(.system(size: 14, weight: .semibold))
                .foregroundStyle(.white)
        }
    }
}

extension View {
    func appleCard(cornerRadius: CGFloat = 22, borderTint: Color? = nil) -> some View {
        modifier(AppleCardModifier(cornerRadius: cornerRadius, borderTint: borderTint))
    }

    func liquidGlassCapsule(tint: Color? = nil, interactive: Bool = false) -> some View {
        modifier(LiquidGlassCapsuleModifier(tint: tint, interactive: interactive))
    }

    func liquidGlassCircle(interactive: Bool = true) -> some View {
        modifier(LiquidGlassCircleModifier(interactive: interactive))
    }

    func liquidTabBarMinimizeOnScroll() -> some View {
        modifier(LiquidTabBarBehaviorModifier())
    }

    func appleSectionHeader() -> some View {
        self
            .font(.system(.caption, design: .default).weight(.semibold))
            .tracking(0.6)
            .foregroundStyle(.secondary)
            .textCase(.uppercase)
    }
}
