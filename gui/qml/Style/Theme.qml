pragma Singleton
import QtQuick

QtObject {
    id: t

    // "system" segue l'OS; "light"/"dark" sono override (Gallery e test).
    property string mode: "system"

    readonly property SystemPalette sys: SystemPalette {
        id: systemPalette
        colorGroup: SystemPalette.Active
    }

    // Qt.styleHints.colorScheme richiede Qt >= 6.5. Se la DE non lo espone
    // (Unknown), si ripiega sulla luminosita' della palette di sistema.
    readonly property bool dark: {
        if (mode === "dark")
            return true
        if (mode === "light")
            return false
        const cs = Qt.styleHints.colorScheme
        if (cs === Qt.ColorScheme.Dark)
            return true
        if (cs === Qt.ColorScheme.Light)
            return false
        return sys.window.hslLightness < 0.5
    }

    // ---- superfici ----
    readonly property color bg: dark ? "#0F1115" : "#F4F5F7"
    readonly property color sidebar: dark ? "#12151B" : "#EDEFF2"
    readonly property color surface: dark ? "#171A21" : "#FFFFFF"
    readonly property color surfaceRaised: dark ? "#1E222B" : "#F9FAFB"
    readonly property color surfaceHover: dark ? "#232833" : "#EEF1F5"
    readonly property color border: dark ? "#2A2F3A" : "#D9DDE3"
    readonly property color borderStrong: dark ? "#616C7E" : "#8A93A1"

    // ---- testo ----
    readonly property color text: dark ? "#E6E8EC" : "#14181F"
    readonly property color textMuted: dark ? "#9AA3B2" : "#4B5563"
    // Solo placeholder e disabilitati; comunque >= 4.5:1 sulla superficie.
    readonly property color textDim: dark ? "#7C8598" : "#6B7280"

    // ---- accento e semantici ----
    readonly property color accent: dark ? "#2F6FED" : "#2563EB"
    readonly property color accentHover: dark ? "#2563EB" : "#1D4ED8"
    readonly property color accentText: "#FFFFFF"
    readonly property color success: dark ? "#34D399" : "#047857"
    readonly property color warning: dark ? "#FBBF24" : "#B45309"
    readonly property color danger: dark ? "#F87171" : "#B91C1C"
    readonly property color info: dark ? "#60A5FA" : "#1D4ED8"
    readonly property color focusRing: Qt.alpha(accent, 0.55)
    readonly property color selection: Qt.alpha(accent, dark ? 0.28 : 0.16)
    readonly property color scrim: dark ? "#99000000" : "#66000000"

    // ---- spaziatura (scala 4px) ----
    readonly property int s1: 4
    readonly property int s2: 8
    readonly property int s3: 12
    readonly property int s4: 16
    readonly property int s5: 24
    readonly property int s6: 32

    // ---- forme ----
    readonly property int rControl: 6
    readonly property int rCard: 10
    readonly property int bw: 1

    // ---- dimensioni ----
    readonly property int controlH: 36
    readonly property int controlHCompact: 30
    readonly property int sidebarW: 208
    readonly property int sidebarWCollapsed: 56
    readonly property int statusBarH: 28

    // ---- tipografia (un solo family per proprieta': niente stack CSS) ----
    readonly property string fontFamily: "Inter"
    readonly property string fontMono: "DejaVu Sans Mono"
    readonly property int fsCaption: 12
    readonly property int fsBody: 13
    readonly property int fsLabel: 13
    readonly property int fsTitle: 16
    readonly property int fsPage: 22

    // ---- animazioni ----
    readonly property int durationFast: 120
    readonly property int durationNormal: 180
}
