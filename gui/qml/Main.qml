import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Style
import Components
import Pages

// Guscio definitivo: sidebar + stack di pagine + barra di stato.
// Espone i bridge Python (Jobs, Logs, AppBridge, Settings) tramite
// setContextProperty in gui/app.py.
ApplicationWindow {
    id: win
    visible: true
    width: 1180
    height: 760
    minimumWidth: 960
    minimumHeight: 640
    title: "ScariMusicBot"
    color: Theme.bg

    // sezioni -> pagine (indice nello StackLayout)
    property var nav: [
        { section: "Acquisizione", items: [
            { id: "download", label: "Download",  icon: "download" },
            { id: "recorder", label: "Recorder",  icon: "mic" } ] },
        { section: "Libreria", items: [
            { id: "catalog", label: "Catalogo",  icon: "database" },
            { id: "var",     label: "var",       icon: "layers" },
            { id: "scraper", label: "Scraper",   icon: "globe" } ] },
        { section: "Sistema", items: [
            { id: "activity", label: "Attivita'",   icon: "activity" },
            { id: "settings", label: "Impostazioni", icon: "settings" } ] }
    ]
    property string current: "download"

    RowLayout {
        anchors.fill: parent
        spacing: 0

        Sidebar {
            Layout.fillHeight: true
            model: win.nav
            current: win.current
            onNavigate: (id) => win.current = id
        }
        Rectangle { Layout.fillHeight: true; implicitWidth: Theme.bw; color: Theme.border }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            StackLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: ["download","recorder","catalog","var","scraper","activity","settings"].indexOf(win.current)
                DownloadPage {}
                RecorderPage {}
                CatalogPage {}
                VarPage { id: varPage }
                ScraperPage {}
                ActivityPage {}
                SettingsPage {}
            }
            Rectangle { Layout.fillWidth: true; implicitHeight: Theme.bw; color: Theme.border }
            AppStatusBar {
                Layout.fillWidth: true
                message: AppBridge.message || ""
                level: AppBridge.level || "info"
                onOpenActivity: win.current = "activity"
            }
        }
    }

    property string _msg: ""
    property string _lvl: "info"

    Component.onCompleted: console.log("[main] QML caricato, sezione:", win.current)
}
