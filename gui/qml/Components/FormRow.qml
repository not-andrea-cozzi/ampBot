import QtQuick
import QtQuick.Layouts
import Style

GridLayout {
    id: root
    property alias label: labelText.text
    default property alias content: fieldHost.data

    columns: width < 560 ? 1 : 2
    columnSpacing: Theme.s4
    rowSpacing: Theme.s2
    Layout.fillWidth: true

    Text {
        id: labelText
        Layout.preferredWidth: root.columns === 2 ? 160 : -1
        Layout.fillWidth: root.columns === 1
        Layout.alignment: Qt.AlignTop
        color: Theme.textMuted
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fsLabel
        elide: Text.ElideRight
    }

    ColumnLayout {
        id: fieldHost
        Layout.fillWidth: true
        spacing: Theme.s1
    }
}
