import QtQuick
import QtQuick.Layouts
import Style
import Components
import QtQuick.Controls

// Pagina Download: accoda URL YouTube per download + tag.
ScrollView {
    id: root
    Layout.fillWidth: true
    Layout.fillHeight: true
    ColumnLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: Theme.s4

        SectionHeader {
            title: "Download"
            description: "Scarica URL YouTube/YouTube Music e scrivi i tag M4A."
        }

        Card {
            title: "Sorgenti"
            Layout.fillWidth: true
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.s3
                TextEdit {
                    id: urlArea
                    Layout.fillWidth: true
                    text: ""
                    font.family: Theme.fontMono
                    font.pixelSize: Theme.fsBody
                }
                RowLayout {
                    spacing: Theme.s2
                    Text {
                        text: urlArea.text.toString().split("\n").filter(function(l){return l.trim() !== "" && !l.trim().startsWith("#");}).length + " URL valide"
                        color: Theme.textMuted
                        font.pixelSize: Theme.fsCaption
                    }
                    Item { Layout.fillWidth: true }
                }
            }
        }

        Card {
            title: "Opzioni"
            Layout.fillWidth: true
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.s3
                AppTextField {
                    label: "Output dir"
                    placeholderText: "Vuoto = valore globale da Impostazioni"
                }
                RowLayout {
                    spacing: Theme.s2
                    Text { text: "Worker download"; color: Theme.textMuted; font.pixelSize: Theme.fsCaption }
                    AppSpinBox {
                        Layout.preferredWidth: 110
                        from: 1; to: 8; value: 3
                    }
                    Text { text: "Worker tag"; color: Theme.textMuted; font.pixelSize: Theme.fsCaption }
                    AppSpinBox {
                        Layout.preferredWidth: 110
                        from: 1; to: 8; value: 3
                    }
                    Item { Layout.fillWidth: true }
                }
                RowLayout {
                    spacing: Theme.s2
                    AppCheck { text: "Disabilita DB" }
                    AppCheck { text: "Disabilita Spotify" }
                    AppCheck { text: "Log DEBUG" }
                    Item { Layout.fillWidth: true }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.s2
            AppButton {
                text: "Aggiungi alla coda"
                variant: "primary"
                icon.source: Qt.resolvedUrl("../../assets/icons/plus.svg")
                onClicked: {
                    var urls = urlArea.text.toString().split("\n").map(function(l){return l.trim();}).filter(function(l){return l !== "" && !l.startsWith("#");});
                    if (urls.length === 0) return;
                    Jobs.enqueue("download", "Download " + urls.length + " URL", {urls: urls, overrides: {}});
                    urlArea.text = "";
                }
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
