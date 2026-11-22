import QtQuick
import QtQuick.Layouts
import Style

RowLayout {
    id: root
    property string title: ""
    property string description: ""
    default property alias actions: actionsRow.data

    spacing: Theme.s4

    ColumnLayout {
        Layout.fillWidth: true
        spacing: Theme.s1

        Text {
            Layout.fillWidth: true
            text: root.title
            color: Theme.text
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fsPage
            font.weight: Font.DemiBold
            elide: Text.ElideRight
        }

        Text {
            visible: root.description !== ""
            Layout.fillWidth: true
            text: root.description
            color: Theme.textMuted
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fsBody
            wrapMode: Text.Wrap
        }
    }

    RowLayout {
        id: actionsRow
        spacing: Theme.s2
    }
}
