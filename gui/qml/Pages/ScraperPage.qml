import QtQuick
import QtQuick.Layouts
import Style
import Components
import QtQuick.Controls

// Pagina Scraper: accoda un processo figlio scraper.py (album/artista AMP).
ScrollView {
    id: root
    ColumnLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: Theme.s4

        SectionHeader {
            title: "Scraper"
            description: "Estrae tracce da un album o da un artista Apple Music e le salva sul DB."
        }

        Card {
            title: "Sorgente"
            Layout.fillWidth: true
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.s3
                AppTextField {
                    id: urlField
                    label: "URL Apple Music"
                    placeholderText: "https://music.apple.com/it/album/... o /artist/..."
                }
            }
        }

        Card {
            title: "Autenticazione"
            Layout.fillWidth: true
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.s3
                AppTextField {
                    id: tokenField
                    label: "AMP bearer token"
                    echoMode: TextInput.Password
                    placeholderText: "Vuoto = AMP_BEARER_TOKEN / default"
                }
                Text {
                    text: "Il token viaggia in ambiente del processo, mai come argomento CLI."
                    color: Theme.textDim
                    font.pixelSize: Theme.fsCaption
                    wrapMode: Text.Wrap
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.s2
            AppButton {
                text: "Accoda scraper"
                variant: "primary"
                icon.source: Qt.resolvedUrl("../../assets/icons/globe.svg")
                enabled: urlField.text !== ""
                onClicked: {
                    Jobs.enqueue("scraper", "Scraper " + urlField.text, {
                        url: urlField.text,
                        token: tokenField.text,
                        overrides: {}
                    });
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
