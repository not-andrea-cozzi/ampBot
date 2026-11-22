import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Qt.labs.qmlmodels
import Style
import Components
import ".."

ScrollView {
    id: page
    clip: true
    contentWidth: availableWidth
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

    ColumnLayout {
        width: page.availableWidth
        spacing: 0

        ColumnLayout {
            Layout.fillWidth: true
            Layout.maximumWidth: 960
            Layout.alignment: Qt.AlignHCenter
            Layout.margins: Theme.s5
            spacing: Theme.s4

            SectionHeader {
                Layout.fillWidth: true
                title: Strings.galleryTitle
                description: Strings.gallerySubtitle

                AppButton {
                    text: "Azione primaria"
                    variant: "primary"
                    icon.source: Qt.resolvedUrl("../../assets/icons/download.svg")
                }
                AppButton {
                    text: "Secondaria"
                }
            }

            Card {
                Layout.fillWidth: true
                title: "Tema"
                subtitle: "Verifica chiaroscuro e sistema (Theme.mode)"

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.s2

                    AppButton {
                        text: "Sistema"
                        onClicked: Theme.mode = "system"
                    }
                    AppButton {
                        text: "Chiaro"
                        onClicked: Theme.mode = "light"
                    }
                    AppButton {
                        text: "Scuro"
                        onClicked: Theme.mode = "dark"
                    }

                    Item { Layout.fillWidth: true }

                    Text {
                        text: "mode: " + Theme.mode + "  dark: " + (Theme.dark ? "sì" : "no")
                        color: Theme.textMuted
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fsCaption
                        elide: Text.ElideRight
                    }
                }
            }

            Card {
                Layout.fillWidth: true
                title: "Bottoni"
                subtitle: "Varianti, icona, focus e stato disabilitato"

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: Theme.s3

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.s2

                        AppButton { text: "Primary"; variant: "primary" }
                        AppButton { text: "Secondary" }
                        AppButton { text: "Danger"; variant: "danger" }
                        AppButton { text: "Ghost"; variant: "ghost" }
                        AppButton { text: "Disabilitato"; enabled: false }
                        Item { Layout.fillWidth: true }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.s2

                        AppButton {
                            text: "Con icona"
                            icon.source: Qt.resolvedUrl("../../assets/icons/download.svg")
                        }
                        AppButton {
                            text: "Primary con icona"
                            variant: "primary"
                            icon.source: Qt.resolvedUrl("../../assets/icons/play.svg")
                        }
                        AppButton {
                            text: "Elimina"
                            variant: "danger"
                            icon.source: Qt.resolvedUrl("../../assets/icons/trash-2.svg")
                        }
                        Item { Layout.fillWidth: true }
                    }
                }
            }

            Card {
                Layout.fillWidth: true
                title: "Campi"
                subtitle: "Stati normal, focus, invalid e hint"

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: Theme.s3

                    FormRow {
                        Layout.fillWidth: true
                        label: "Cartella di output"
                        AppTextField {
                            Layout.fillWidth: true
                            text: "/home/coco/Music"
                            hint: "Vuoto = valore globale da Impostazioni"
                        }
                    }

                    FormRow {
                        Layout.fillWidth: true
                        label: "ISRC"
                        AppTextField {
                            Layout.fillWidth: true
                            text: "ITABC1234567"
                            invalid: true
                            errorText: "Formato non valido (12 caratteri)"
                        }
                    }

                    FormRow {
                        Layout.fillWidth: true
                        label: "Note"
                        AppTextArea {
                            Layout.fillWidth: true
                            placeholderText: "Una URL per riga..."
                            text: "https://music.youtube.com/watch?v=esempio\n# riga ignorata"
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.s3

                        AppComboBox {
                            Layout.preferredWidth: 220
                            model: ["Nessuno", "Apple Music", "Spotify"]
                            currentIndex: 1
                        }
                        AppSpinBox {
                            value: 4
                            from: 1
                            to: 16
                        }
                        Item { Layout.fillWidth: true }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.s4

                        AppCheck { text: "Disabilita DB"; checked: true }
                        AppCheck { text: "Disabilita Spotify" }
                        AppCheck { text: "Opzione non valida"; invalid: true }
                        Item { Layout.fillWidth: true }
                    }
                }
            }

            Card {
                Layout.fillWidth: true
                title: "Feedback"
                subtitle: "Badge, banner e progresso"

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: Theme.s3

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.s2
                        Badge { text: "Neutro" }
                        Badge { text: "Successo"; tone: "success" }
                        Badge { text: "Attenzione"; tone: "warning" }
                        Badge { text: "Errore"; tone: "danger" }
                        Badge { text: "Info"; tone: "info" }
                        Item { Layout.fillWidth: true }
                    }

                    Banner {
                        Layout.fillWidth: true
                        tone: "info"
                        text: "Le modifiche dalle Impostazioni valgono dal prossimo job."
                    }

                    Banner {
                        Layout.fillWidth: true
                        tone: "danger"
                        text: "Connessione al database fallita: credenziali non valide."
                        actionText: "Riprova"
                        iconSource: Qt.resolvedUrl("../../assets/icons/alert-triangle.svg")
                        onActionClicked: console.log("[gallery] banner action")
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.s3
                        ProgressBar {
                            Layout.fillWidth: true
                            value: 0.42
                        }
                        ProgressBar {
                            Layout.preferredWidth: 160
                            indeterminate: true
                        }
                    }
                }
            }

            Card {
                Layout.fillWidth: true
                title: "Tabella"
                subtitle: "Intestazione sincronizzata, righe alternate, selezione"

                DataTable {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 240
                    model: demoModel
                    columns: [
                        { title: "Titolo", role: "display", width: 280 },
                        { title: "Artista", role: "display", width: 220 },
                        { title: "Anno", role: "display", width: 90 },
                        { title: "ISRC", role: "display", width: 160 }
                    ]
                }
            }

            Card {
                Layout.fillWidth: true
                title: "Empty state"

                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 220
                    radius: Theme.rControl
                    color: Theme.bg

                    EmptyState {
                        anchors.centerIn: parent
                        iconSource: Qt.resolvedUrl("../../assets/icons/music.svg")
                        title: Strings.emptyTitle
                        text: "Aggiungi una sorgente per iniziare, oppure apri le Impostazioni per configurare il database."
                        AppButton {
                            text: "Apri Impostazioni"
                            variant: "primary"
                        }
                    }
                }
            }

            Card {
                Layout.fillWidth: true
                title: "Sidebar"
                subtitle: "Sezioni, stato attivo, versione collassata"

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.s4

                    Rectangle {
                        Layout.preferredWidth: 220
                        Layout.preferredHeight: 340
                        color: Theme.bg

                        Sidebar {
                            anchors.fill: parent
                            model: page.demoNav
                            current: "download"
                        }
                    }

                    Rectangle {
                        Layout.preferredWidth: 80
                        Layout.preferredHeight: 340
                        color: Theme.bg

                        Sidebar {
                            anchors.fill: parent
                            model: page.demoNav
                            current: "catalog"
                            collapsed: true
                        }
                    }

                    Item { Layout.fillWidth: true }
                }
            }

            Card {
                Layout.fillWidth: true
                title: "Barra di stato"

                AppStatusBar {
                    Layout.fillWidth: true
                    message: "Ultimo messaggio: elaborazione completata"
                    level: "success"
                    activeText: "Download"
                    activeDone: 3
                    activeTotal: 10
                    queued: 2
                }
            }

            Card {
                Layout.fillWidth: true
                title: "Tipografia e stringhe lunghe"
                subtitle: "Elisione e wrapping con testi da 300 caratteri"

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: Theme.s2

                    Text {
                        Layout.fillWidth: true
                        text: "Pagina — " + Theme.fsPage
                        color: Theme.text
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fsPage
                        font.weight: Font.DemiBold
                        elide: Text.ElideRight
                    }
                    Text {
                        Layout.fillWidth: true
                        text: "Titolo — " + Theme.fsTitle
                        color: Theme.text
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fsTitle
                        font.weight: Font.DemiBold
                        elide: Text.ElideRight
                    }
                    Text {
                        Layout.fillWidth: true
                        text: "Corpo — " + Theme.fsBody
                        color: Theme.text
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fsBody
                        elide: Text.ElideRight
                    }
                    Text {
                        Layout.fillWidth: true
                        text: "Didascalia — " + Theme.fsCaption
                        color: Theme.textMuted
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fsCaption
                        elide: Text.ElideRight
                    }
                    Text {
                        Layout.fillWidth: true
                        text: page.longText
                        color: Theme.textMuted
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fsBody
                        wrapMode: Text.Wrap
                    }
                    AppTextField {
                        Layout.fillWidth: true
                        text: page.longText
                    }
                }
            }

            Card {
                Layout.fillWidth: true
                title: "Spaziature"

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.s3

                    Repeater {
                        model: [
                            { label: "s1", value: Theme.s1 },
                            { label: "s2", value: Theme.s2 },
                            { label: "s3", value: Theme.s3 },
                            { label: "s4", value: Theme.s4 },
                            { label: "s5", value: Theme.s5 },
                            { label: "s6", value: Theme.s6 }
                        ]

                        delegate: ColumnLayout {
                            required property var modelData
                            spacing: Theme.s1
                            Rectangle {
                                implicitWidth: modelData.value
                                implicitHeight: 24
                                radius: 3
                                color: Theme.accent
                            }
                            Text {
                                text: modelData.label + " = " + modelData.value
                                color: Theme.textDim
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fsCaption
                            }
                        }
                    }

                    Item { Layout.fillWidth: true }
                }
            }
        }
    }

    property var demoNav: [
        { section: "Acquisizione", items: [
            { id: "download", label: "Download", icon: "download" },
            { id: "recorder", label: "Recorder", icon: "mic" }
        ] },
        { section: "Libreria", items: [
            { id: "catalog", label: "Catalogo", icon: "database" },
            { id: "var", label: "var", icon: "layers" },
            { id: "scraper", label: "Scraper", icon: "globe" }
        ] },
        { section: "Sistema", items: [
            { id: "activity", label: "Attivita'", icon: "activity" },
            { id: "settings", label: "Impostazioni", icon: "settings" }
        ] }
    ]

    property string longText: "Lorem ipsum dolor sit amet, consectetur adipiscing elit. Sed do eiusmod tempor incididunt ut labore et dolore magna aliqua. Ut enim ad minim veniam, quis nostrud exercitation ullamco laboris nisi ut aliquip ex ea commodo consequat. Duis aute irure dolor in reprehenderit in voluptate velit esse cillum dolore eu fugiat nulla pariatur."

    TableModel {
        id: demoModel

        TableModelColumn { display: "name" }
        TableModelColumn { display: "artist" }
        TableModelColumn { display: "year" }
        TableModelColumn { display: "isrc" }

        rows: [
            { name: "Abbey Road", artist: "The Beatles", year: 1969, isrc: "GBAYE0601498" },
            { name: "The Dark Side of the Moon", artist: "Pink Floyd", year: 1973, isrc: "GBN9Y1100083" },
            { name: "Kind of Blue", artist: "Miles Davis", year: 1959, isrc: "USSM15900115" },
            { name: "Random Access Memories", artist: "Daft Punk", year: 2013, isrc: "FRX991300010" },
            { name: "OK Computer", artist: "Radiohead", year: 1997, isrc: "GBAYE9700114" }
        ]
    }
}
