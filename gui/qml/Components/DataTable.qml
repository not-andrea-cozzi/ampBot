import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Style

Item {
    id: root
    // Ogni colonna: { title: "...", role: "nome_ruolo", width: 160 }
    property var model: null
    property var columns: []
    property int rowHeight: 34
    property bool alternating: true

    implicitWidth: 480
    implicitHeight: 320

    ListModel {
        id: headerModel
    }

    function rebuildHeader() {
        headerModel.clear()
        for (let i = 0; i < root.columns.length; ++i)
            headerModel.append({ title: root.columns[i].title })
    }

    Component.onCompleted: rebuildHeader()
    onColumnsChanged: rebuildHeader()

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        HorizontalHeaderView {
            id: header
            Layout.fillWidth: true
            Layout.preferredHeight: 32
            clip: true
            syncView: table
            model: headerModel

            delegate: Rectangle {
                required property string title

                implicitHeight: 32
                color: Theme.surfaceRaised

                Text {
                    anchors.fill: parent
                    anchors.leftMargin: Theme.s3
                    anchors.rightMargin: Theme.s3
                    text: title
                    color: Theme.textMuted
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fsCaption
                    font.weight: Font.DemiBold
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }

                Rectangle {
                    anchors.bottom: parent.bottom
                    width: parent.width
                    height: Theme.bw
                    color: Theme.border
                }
            }
        }

        TableView {
            id: table
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            model: root.model
            boundsBehavior: Flickable.StopAtBounds
            selectionMode: TableView.SingleSelection
            selectionBehavior: TableView.SelectRows

            columnWidthProvider: function (column) {
                const spec = root.columns[column]
                return spec && spec.width ? spec.width : 140
            }

            rowHeightProvider: function (row) {
                return root.rowHeight
            }

            delegate: Rectangle {
                required property int row
                required property int column
                required property var model

                implicitHeight: root.rowHeight
                color: {
                    const selected = table.selectionModel
                                     && table.selectionModel.hasSelection
                                     && table.selectionModel.currentIndex.row === row
                    if (selected)
                        return Theme.selection
                    if (root.alternating && row % 2 === 1)
                        return Theme.surfaceRaised
                    return "transparent"
                }

                Text {
                    anchors.fill: parent
                    anchors.leftMargin: Theme.s3
                    anchors.rightMargin: Theme.s3
                    text: {
                        const spec = root.columns[column]
                        if (!spec || !model)
                            return ""
                        const value = model[spec.role]
                        return value === undefined || value === null ? "" : String(value)
                    }
                    color: Theme.text
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fsBody
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
            }
        }
    }
}
