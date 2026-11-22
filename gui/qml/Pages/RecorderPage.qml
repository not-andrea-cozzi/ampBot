import QtQuick
import QtQuick.Layouts
import Style
import Components
import QtQuick.Controls

// Pagina Recorder (stub Fase 4: prerequisiti placeholder).
ScrollView {
    id: root
    ColumnLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: Theme.s4

        SectionHeader {
            title: "Recorder"
            description: "Registra tracce Spotify in esecuzione."
        }

        Card {
            title: "Prerequisiti"
            Layout.fillWidth: true
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.s3
                RowLayout {
                    spacing: Theme.s2
                    Badge { text: "ffmpeg"; tone: "neutral" }
                    Badge { text: "playerctl"; tone: "neutral" }
                    Badge { text: "pactl"; tone: "neutral" }
                    Item { Layout.fillWidth: true }
                }
                AppButton {
                    text: "Ricontrolla"
                    variant: "ghost"
                    Layout.preferredWidth: 110
                }
            }
        }

        Card {
            title: "Tracce"
            Layout.fillWidth: true
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.s3
                TextEdit {
                    id: idsArea
                    Layout.fillWidth: true
                    text: ""
                    font.family: Theme.fontMono
                    font.pixelSize: Theme.fsBody
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.s2
            AppButton {
                text: "Accoda registrazione"
                variant: "primary"
                icon.source: Qt.resolvedUrl("../../assets/icons/mic.svg")
                enabled: false
                Layout.fillWidth: true
            }
            AppButton {
                text: "Vai alla coda"
                variant: "ghost"
                onClicked: win.current = "activity"
                Layout.fillWidth: true
            }
        }
    }
}
