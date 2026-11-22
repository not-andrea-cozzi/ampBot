import QtQuick
import QtQuick.Layouts
import Style
import Components
import QtQuick.Controls

// Pagina var: accoda un job var.py (download YT Music + tagging da DB).
ScrollView {
    id: root
    property int collectionId: 0
    onCollectionIdChanged: {
        if (collectionId > 0) cidField.text = String(collectionId)
    }
    ColumnLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: Theme.s4

        SectionHeader {
            title: "var"
            description: "Scarica un album/playlist YouTube Music e applica i tag dalle tracce Apple Music nel DB."
        }

        Card {
            title: "Sorgente"
            Layout.fillWidth: true
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.s3
                AppTextField {
                    id: urlField
                    label: "URL YouTube Music"
                    placeholderText: "https://music.youtube.com/playlist?list=..."
                }
                RowLayout {
                    spacing: Theme.s2
                    AppTextField {
                        id: cidField
                        label: "collection_id"
                        placeholderText: "Es. 6812476961"
                        inputMethodHints: Qt.ImhDigitsOnly
                        Layout.fillWidth: true
                    }
                    AppButton {
                        text: "Scegli"
                        variant: "ghost"
                        Layout.preferredWidth: 80
                    }
                }
            }
        }

        Card {
            title: "Opzioni"
            Layout.fillWidth: true
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.s3
                RowLayout {
                    spacing: Theme.s2
                    AppCheck { id: forceVarious; text: "Forza Various Artists" }
                    AppCheck { id: noEnrich; text: "No arricchimento" }
                    AppCheck { id: dryRun; text: "Solo anteprima (dry-run)" }
                    Item { Layout.fillWidth: true }
                }
                Text {
                    text: "Forza Various: impone aART='Various Artists' e cpil=True anche se il DB non lo indica."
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
                text: "Accoda var"
                variant: "primary"
                icon.source: Qt.resolvedUrl("../../assets/icons/layers.svg")
                enabled: urlField.text !== "" && cidField.text !== ""
                onClicked: {
                    Jobs.enqueue("var", "var " + cidField.text, {
                        url: urlField.text,
                        collection_id: parseInt(cidField.text),
                        force_various: forceVarious.checked,
                        no_enrich: noEnrich.checked,
                        dry_run: dryRun.checked,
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
