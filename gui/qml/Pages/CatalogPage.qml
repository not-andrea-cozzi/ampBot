import QtQuick
import QtQuick.Layouts
import QtQuick.Controls
import ".."
import Style
import Components

// Pagina Catalogo: ricerca tracce/album/artisti nel DB Apple Music,
// dettaglio record e modifica con controllo ottimistico di concorrenza.
SplitView {
    id: root
    orientation: Qt.Horizontal
    Layout.fillWidth: true
    Layout.fillHeight: true

    // ---------- sinistra: ricerca + risultati ----------
    ColumnLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.preferredWidth: 520
        spacing: Theme.s4

        SectionHeader {
            title: "Catalogo"
            description: "Ricerca tracce, album, artisti nel database Apple Music."
        }

        Card {
            title: "Ricerca"
            Layout.fillWidth: true
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.s3

                RowLayout {
                    spacing: Theme.s2
                    AppButton {
                        text: "Tracce"; checkable: true; checked: root.entity === "track"
                        onClicked: root.entity = "track"
                        Layout.fillWidth: true
                    }
                    AppButton {
                        text: "Album"; checkable: true; checked: root.entity === "album"
                        onClicked: root.entity = "album"
                        Layout.fillWidth: true
                    }
                    AppButton {
                        text: "Artisti"; checkable: true; checked: root.entity === "artist"
                        onClicked: root.entity = "artist"
                        Layout.fillWidth: true
                    }
                }

                AppTextField {
                    id: searchField
                    Layout.fillWidth: true
                    label: "Cerca titolo/artista/album/ISRC"
                    hint: "Almeno 2 caratteri"
                    onAccepted: doSearch()
                }

                RowLayout {
                    spacing: Theme.s2
                    AppButton {
                        text: Strings.search
                        variant: "primary"
                        icon.source: Qt.resolvedUrl("../../assets/icons/search.svg")
                        enabled: searchField.text.length >= 2
                        onClicked: doSearch()
                    }
                    AppButton {
                        text: Strings.clear
                        variant: "ghost"
                        onClicked: {
                            searchField.text = ""
                            Catalog.results.setRows([])
                        }
                        Layout.fillWidth: true
                    }
                }

                Timer {
                    id: debounce
                    interval: 300
                    repeat: false
                    onTriggered: {
                        if (searchField.text.length >= 2) doSearch()
                    }
                }

                function doSearch() {
                    debounce.stop()
                    Catalog.search(searchField.text, root.entity)
                }

                // Ricerca automatica al cambio testo (debounce).
                Component.onCompleted: searchField.textChanged.connect(
                    () => { if (searchField.text.length >= 2) debounce.start() }
                )
            }
        }

        Card {
            title: "Risultati"
            subtitle: Catalog.results.rowCount + " elementi"
            Layout.fillWidth: true
            Layout.fillHeight: true
            ListView {
                id: resultList
                Layout.fillWidth: true
                Layout.fillHeight: true
                model: Catalog.results
                currentIndex: root.selectedIndex
                delegate: Rectangle {
                    width: ListView.view.width
                    implicitHeight: 44
                    color: ListView.isCurrentItem ? Theme.selection : "transparent"
                    border.width: Theme.bw
                    border.color: Theme.border
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: Theme.s2
                        spacing: Theme.s1
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Theme.s2
                            Text {
                                text: model.name
                                color: Theme.text
                                font.pixelSize: Theme.fsBody
                                elide: Text.ElideRight
                            }
                            Badge {
                                text: model.entity
                                tone: model.entity === "track" ? "info" : (model.entity === "album" ? "success" : "neutral")
                            }
                        }
                        Text {
                            text: model.subtitle
                            color: Theme.textMuted
                            font.pixelSize: Theme.fsCaption
                            elide: Text.ElideRight
                        }
                    }
                    MouseArea {
                        anchors.fill: parent
                        onClicked: {
                            resultList.currentIndex = index
                            root.selectedIndex = index
                            root.showDetail(model)
                        }
                    }
                }
            }
        }
    }

    // ---------- destra: dettaglio + modifica ----------
    Rectangle {
        id: detailPanel
        Layout.fillWidth: true
        Layout.preferredWidth: 420
        color: Theme.surface
        border.width: Theme.bw
        border.color: Theme.border
        radius: Theme.rCard
        ColumnLayout {
            anchors.fill: parent
            anchors.margins: Theme.s5
            spacing: Theme.s4

            Text {
                id: detailTitle
                text: "Seleziona un elemento per vederne i dettagli."
                color: Theme.textMuted
                font.pixelSize: Theme.fsCaption
                wrapMode: Text.Wrap
                visible: root.selectedIndex < 0
            }

            ColumnLayout {
                id: detailForm
                visible: root.selectedIndex >= 0 && !root.editing
                Layout.fillWidth: true
                spacing: Theme.s3

                FormRow {
                    Layout.fillWidth: true
                    label: "ID"
                    AppTextField {
                        readOnly: true
                        text: root.currentRow.id
                        Layout.fillWidth: true
                    }
                }
                FormRow {
                    Layout.fillWidth: true
                    label: "Tipo"
                    AppTextField {
                        readOnly: true
                        text: root.currentRow.entity
                        Layout.fillWidth: true
                    }
                }
                FormRow {
                    Layout.fillWidth: true
                    label: "Nome / Titolo"
                    AppTextField {
                        id: fieldName
                        readOnly: true
                        text: root.currentRow.name
                        Layout.fillWidth: true
                    }
                }
                FormRow {
                    Layout.fillWidth: true
                    label: "Artista / collezione"
                    AppTextField {
                        readOnly: true
                        text: root.currentRow.subtitle
                        Layout.fillWidth: true
                    }
                }
                // Campi specifici traccia.
                FormRow {
                    visible: root.currentRow.entity === "track"
                    Layout.fillWidth: true
                    label: "ISRC"
                    AppTextField {
                        id: fieldIsrc
                        readOnly: true
                        text: root.currentRow.isrc
                        Layout.fillWidth: true
                    }
                }
                FormRow {
                    visible: root.currentRow.entity === "track"
                    Layout.fillWidth: true
                    label: "Genere"
                    AppTextField {
                        id: fieldGenre
                        readOnly: true
                        text: root.currentRow.genre
                        Layout.fillWidth: true
                    }
                }
                FormRow {
                    visible: root.currentRow.entity === "track"
                    Layout.fillWidth: true
                    label: "Explicitness"
                    AppTextField {
                        id: fieldExpl
                        readOnly: true
                        text: root.currentRow.explicitness
                        Layout.fillWidth: true
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.s2
                    AppButton {
                        text: "Modifica"
                        variant: "secondary"
                        onClicked: root.startEdit()
                        Layout.fillWidth: true
                    }
                    AppButton {
                        text: Strings.useInVar
                        variant: "primary"
                        icon.source: Qt.resolvedUrl("../../assets/icons/layers.svg")
                        enabled: root.currentRow.entity === "track" && root.currentRow.collectionId !== ""
                        onClicked: {
                            root.picked(root.currentRow.collectionId)
                        }
                        Layout.fillWidth: true
                    }
                    AppButton {
                        text: Strings.copyIsrc
                        variant: "ghost"
                        enabled: root.currentRow.isrc !== ""
                        onClicked: {
                            AppBridge.setLastMessage("ISRC: " + root.currentRow.isrc, "info")
                        }
                        Layout.fillWidth: true
                    }
                }
            }

            // ---------- form di modifica ----------
            ColumnLayout {
                id: editForm
                visible: root.editing
                Layout.fillWidth: true
                spacing: Theme.s3

                Text {
                    text: "Modifica record"
                    color: Theme.text
                    font.pixelSize: Theme.fsTitle
                    font.weight: Font.DemiBold
                }
                Text {
                    text: "I valori attesi vengono confrontati prima di salvare (controllo ottimistico)."
                    color: Theme.textMuted
                    font.pixelSize: Theme.fsCaption
                    wrapMode: Text.Wrap
                }

                // Campi dinamici generati da editFields.
                Repeater {
                    model: root.editFields
                    delegate: ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Theme.s1
                        Text {
                            text: modelData.label
                            color: Theme.textMuted
                            font.pixelSize: Theme.fsCaption
                            elide: Text.ElideRight
                        }
                        TextField {
                            id: editField
                            Layout.fillWidth: true
                            readOnly: modelData.readonly
                            text: modelData.value
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fsBody
                            background: Rectangle {
                                radius: Theme.rControl
                                color: editField.enabled ? Theme.surface : Theme.surfaceRaised
                                border.width: Theme.bw
                                border.color: modelData.invalid
                                              ? Theme.danger
                                              : (editField.activeFocus ? Theme.accent : Theme.borderStrong)
                            }
                            onTextChanged: modelData.value = editField.text
                        }
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.s2
                    AppButton {
                        text: Strings.cancel
                        variant: "ghost"
                        onClicked: root.cancelEdit()
                        Layout.fillWidth: true
                    }
                    AppButton {
                        text: Strings.save
                        variant: "primary"
                        enabled: root.formValid
                        onClicked: root.saveEdit()
                        Layout.fillWidth: true
                    }
                }

                Text {
                    id: editStatus
                    color: Theme.danger
                    font.pixelSize: Theme.fsCaption
                    wrapMode: Text.Wrap
                    visible: editStatus.text !== ""
                }
            }
        }
    }

    // ---------- stato ----------
    property string entity: "track"
    property int selectedIndex: -1
    property bool editing: false
    property var currentRow: {}
    property var editFields: []
    property var originalRow: null
    property bool formValid: false

    Component.onCompleted: {
        root.currentRow = {
            id: "", entity: "", name: "", subtitle: "", isrc: "",
            genre: "", explicitness: "", collectionId: ""
        }
    }

    signal picked(string collectionId)

    function showDetail(row) {
        root.currentRow = row
        root.originalRow = JSON.parse(JSON.stringify(row))
        root.editing = false
        root.editStatus.text = ""
    }

    function startEdit() {
        if (!root.currentRow) return
        // Costruisce i campi modificabili in base all'entità.
        var fields = []
        var specs
        if (root.currentRow.entity === "track") {
            specs = [
                { key: "track_name", label: "Titolo", readonly: false },
                { key: "artist_name", label: "Artista", readonly: false },
                { key: "collection_name", label: "Album", readonly: false },
                { key: "track_number", label: "Numero traccia", readonly: false },
                { key: "disc_number", label: "Numero disco", readonly: false },
                { key: "isrc", label: "ISRC", readonly: false },
                { key: "primary_genre_name", label: "Genere", readonly: false },
                { key: "track_explicitness", label: "Explicitness", readonly: false },
            ]
        } else if (root.currentRow.entity === "album") {
            specs = [
                { key: "collection_name", label: "Nome album", readonly: false },
                { key: "artist_name", label: "Artista", readonly: false },
                { key: "primary_genre_name", label: "Genere", readonly: false },
                { key: "track_count", label: "Numero tracce", readonly: false },
                { key: "is_compilation", label: "Compilation", readonly: false },
                { key: "upc", label: "UPC", readonly: false },
            ]
        } else {
            specs = [
                { key: "artist_name", label: "Nome artista", readonly: false },
                { key: "primary_genre_name", label: "Genere", readonly: false },
            ]
        }
        for (var i = 0; i < specs.length; i++) {
            var s = specs[i]
            var val = root.currentRow[s.key]
            if (val === undefined) val = ""
            fields.push({
                key: s.key,
                label: s.label,
                readonly: s.readonly,
                value: val,
                invalid: false,
                errorText: "",
            })
        }
        root.editFields = fields
        root.formValid = true
        root.editing = true
        root.editStatus.text = ""
    }

    function cancelEdit() {
        root.editing = false
        root.editFields = []
        root.editStatus.text = ""
    }

    function saveEdit() {
        // Raccoglie cambiamenti vs valori originali.
        var changes = {}
        var expected = {}
        var hasChanges = false
        for (var i = 0; i < root.editFields.length; i++) {
            var f = root.editFields[i]
            var orig = root.originalRow[f.key]
            if (orig === undefined) orig = ""
            if (String(f.value) !== String(orig)) {
                changes[f.key] = f.value
                expected[f.key] = orig
                hasChanges = true
            }
        }
        if (!hasChanges) {
            root.cancelEdit()
            return
        }
        // Il modello di DB (track/album/artist) si deriva dall'id e dall'entità.
        // pk: per track è track_id, per album collection_id, per artista artist_id.
        var pk = root.currentRow.id
        Catalog.updateEntity(root.currentRow.entity, pk, JSON.stringify(expected), JSON.stringify(changes))
    }

    Connections {
        target: Catalog
        function onUpdateResult(json) {
            var res = JSON.parse(json)
            if (res.ok) {
                root.editing = false
                root.editFields = []
                root.editStatus.text = ""
                // Aggiorna la riga corrente con i nuovi valori.
                for (var k in res.campi) {
                    root.currentRow[k] = res.campi[k]
                }
                resultList.forceLayout()
                AppBridge.setLastMessage("Record salvato", "success")
            } else if (res.conflitto) {
                root.editStatus.text = "Conflitto: il record è stato modificato da un altro utente (" + res.conflitto + "). Ricarica."
            } else {
                root.editStatus.text = "Errore: " + res.errore
            }
        }
    }
}
