import QtQuick
import QtQuick.Layouts
import QtQuick.Controls
import ".."
import Style
import Components

// Pagina Impostazioni: schema completo, validazione, valori effettivi, credenziali,
// test connessione DB/Spotify.
ScrollView {
    id: root

    // ---------- stato ----------
    property var groups: []
    property int currentGroupIndex: 0
    property string errorBannerText: ""
    property string testBannerText: ""
    property bool testBannerOk: true

    function reloadSchema() {
        var schema = JSON.parse(Settings.schemaJson())
        root.groups = schema
        if (root.groups.length > 0) root.currentGroupIndex = 0
    }

    ColumnLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: Theme.s4

        SectionHeader {
            title: "Impostazioni"
            description: "Variabili .env, test di connessione e valori effettivi."
        }

        // ---------- banner errori / test ----------
        Banner {
            id: errorBanner
            visible: root.errorBannerText !== ""
            tone: "danger"
            text: root.errorBannerText
            Layout.fillWidth: true
        }
        Banner {
            id: testBanner
            visible: root.testBannerText !== ""
            tone: root.testBannerOk ? "success" : "danger"
            text: root.testBannerText
            Layout.fillWidth: true
        }

        // ---------- schema gruppi (caricato da Settings) ----------
        Connections {
            target: Settings
            function onChanged() {
                reloadSchema()
            }
        }

        Component.onCompleted: root.reloadSchema()

        // ---------- selezione gruppo (pulsanti tab) ----------
        RowLayout {
            id: groupTabs
            Layout.fillWidth: true
            spacing: Theme.s2
            Repeater {
                model: root.currentGroupIndex >= 0 ? root.groups.map(function(g) { return g.group }) : []
                delegate: AppButton {
                    text: modelData
                    checkable: true
                    checked: root.currentGroupIndex === index
                    variant: root.currentGroupIndex === index ? "primary" : "secondary"
                    Layout.fillWidth: true
                    onClicked: root.currentGroupIndex = index
                }
            }
        }

        // ---------- pannello gruppo corrente ----------
        Card {
            id: groupCard
            title: root.currentGroupIndex >= 0 ? root.groups[root.currentGroupIndex].group : ""
            Layout.fillWidth: true
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.s3

                Repeater {
                    model: root.currentGroupIndex >= 0 ? root.groups[root.currentGroupIndex].fields : []
                    delegate: Item {
                        Layout.fillWidth: true
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: Theme.s2

                        Text {
                            text: modelData.label
                            color: Theme.textMuted
                            font.pixelSize: Theme.fsCaption
                            elide: Text.ElideRight
                        }

                        // Campo booleano: checkbox.
                        AppCheck {
                            visible: modelData.type === "bool"
                            Layout.fillWidth: true
                            text: modelData.label
                            checked: modelData.value === true || modelData.value === "true"
                            onToggled: Settings.set(modelData.key, checked ? "true" : "false")
                            implicitHeight: Theme.controlHCompact
                        }

                        // Campo testo / segreto / numerico.
                        Rectangle {
                            visible: modelData.type !== "bool"
                            Layout.fillWidth: true
                            radius: Theme.rControl
                            border.width: Theme.bw
                            border.color: modelData.invalid ? Theme.danger : Theme.borderStrong
                            color: Theme.surface

                            ColumnLayout {
                                Layout.fillWidth: true
                                Layout.leftMargin: Theme.s1
                                Layout.rightMargin: Theme.s1
                                Layout.topMargin: Theme.s1
                                Layout.bottomMargin: Theme.s1
                                spacing: Theme.s1

                                TextField {
                                    id: fieldInput
                                    Layout.fillWidth: true
                                    echoMode: modelData.secret && !fieldShow.checked ? TextField.Password : TextField.Normal
                                    text: modelData.value
                                    placeholderText: modelData.hint
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Theme.fsBody
                                    onEditingFinished: {
                                        Settings.set(modelData.key, fieldInput.text)
                                    }
                                }

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: Theme.s1
                                    Item { Layout.fillWidth: true }
                                    AppButton {
                                        id: fieldShow
                                        checkable: true
                                        text: modelData.secret ? "mostra" : ""
                                        variant: "ghost"
                                        Layout.preferredWidth: 60
                                        implicitHeight: Theme.controlHCompact
                                        visible: modelData.secret
                                        font.pixelSize: Theme.fsCaption
                                        onCheckedChanged: fieldInput.echoMode = fieldShow.checked ? TextField.Normal : TextField.Password
                                    }
                                    AppButton {
                                        text: "Salva"
                                        variant: "primary"
                                        implicitHeight: Theme.controlHCompact
                                        Layout.preferredWidth: 60
                                        onClicked: Settings.set(modelData.key, fieldInput.text)
                                    }
                                    AppButton {
                                        text: "Rimuovi"
                                        variant: "danger"
                                        implicitHeight: Theme.controlHCompact
                                        Layout.preferredWidth: 60
                                        onClicked: {
                                            Settings.unset(modelData.key)
                                            fieldInput.text = ""
                                            reloadSchema()
                                        }
                                    }
                                }

                                Text {
                                    visible: modelData.hint !== ""
                                    text: modelData.hint
                                    color: Theme.textDim
                                    font.pixelSize: Theme.fsCaption
                                    wrapMode: Text.Wrap
                                }
                                Text {
                                    visible: modelData.restartNeeded
                                    text: "Richiede riavvio"
                                    color: Theme.warning
                                    font.pixelSize: Theme.fsCaption
                                    font.weight: Font.DemiBold
                                }
                            }
                        }
                    }
                }
                }

                Text {
                    visible: root.currentGroupIndex >= 0 && root.groups[root.currentGroupIndex].fields.length === 0
                    text: "Nessuna impostazione in questo gruppo."
                    color: Theme.textDim
                    font.pixelSize: Theme.fsCaption
                }
            }
        }

        // ---------- valori effettivi ----------
        Card {
            title: "Valori effettivi"
            subtitle: "Vista sola lettura della configurazione attiva (segreti mascherati)."
            Layout.fillWidth: true
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.s3

                TextEdit {
                    id: effectiveValues
                    Layout.fillWidth: true
                    Layout.preferredHeight: 260
                    readOnly: true
                    text: Settings.effectiveValues()
                    font.family: Theme.fontMono
                    font.pixelSize: Theme.fsCaption
                }

                RowLayout {
                    spacing: Theme.s2
                    AppButton {
                        text: "Aggiorna"
                        variant: "secondary"
                        onClicked: effectiveValues.text = Settings.effectiveValues()
                        Layout.fillWidth: true
                    }
                    Item { Layout.fillWidth: true }
                }

                Text {
                    id: configStatus
                    text: Settings.buildConfig() === "" ? "Configurazione valida" : ("ConfigError: " + Settings.buildConfig())
                    color: Settings.buildConfig() === "" ? Theme.success : Theme.danger
                    font.pixelSize: Theme.fsCaption
                }
            }
        }

        // ---------- test connessione ----------
        Card {
            title: "Test connessione"
            Layout.fillWidth: true
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.s3

                RowLayout {
                    spacing: Theme.s2
                    AppButton {
                        text: "Testa database"
                        variant: "secondary"
                        onClicked: Settings.testDatabase()
                        Layout.fillWidth: true
                    }
                    Badge {
                        id: dbBadge
                        text: "n.d."
                        tone: "neutral"
                        Layout.fillWidth: true
                    }
                }

                RowLayout {
                    spacing: Theme.s2
                    AppTextField {
                        id: spotifyClientId
                        Layout.fillWidth: true
                        placeholderText: "SPOTIFY_CLIENT_ID"
                        text: ""
                    }
                    AppTextField {
                        id: spotifyClientSecret
                        Layout.fillWidth: true
                        placeholderText: "SPOTIFY_CLIENT_SECRET"
                        echoMode: TextField.Password
                        text: ""
                    }
                    AppButton {
                        text: "Testa Spotify"
                        variant: "secondary"
                        onClicked: Settings.testSpotify(spotifyClientId.text, spotifyClientSecret.text)
                        Layout.preferredWidth: 110
                    }
                    Badge {
                        id: spotifyBadge
                        text: "n.d."
                        tone: "neutral"
                        Layout.fillWidth: true
                    }
                }

                Text {
                    text: "I segreti viaggiano in ambiente del processo, mai come argomenti CLI né nei log."
                    color: Theme.textDim
                    font.pixelSize: Theme.fsCaption
                    wrapMode: Text.Wrap
                }
            }
        }
    }

    Connections {
        target: Settings
        function onTestResult(json) {
            var res = JSON.parse(json)
            root.testBannerOk = res.ok
            root.testBannerText = res.target + ": " + res.message
            testBanner.visible = true
            if (res.target === "database") {
                dbBadge.text = res.ok ? "ok" : "errore"
                dbBadge.tone = res.ok ? "success" : "danger"
            } else if (res.target === "spotify") {
                spotifyBadge.text = res.ok ? "ok" : "errore"
                spotifyBadge.tone = res.ok ? "success" : "danger"
            }
        }
        function onError(msg) {
            root.errorBannerText = msg
            errorBanner.visible = true
        }
    }
}
