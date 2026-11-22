import QtQuick
import QtQuick.Layouts
import Style

ColumnLayout {
    id: root
    property string iconSource: ""
    property string title: ""
    property string text: ""
    default property alias actions: actionsRow.data

    spacing: Theme.s3
    implicitWidth: 360

    Icon {
        visible: root.iconSource !== ""
        source: root.iconSource
        color: Theme.textDim
        size: 32
        Layout.alignment: Qt.AlignHCenter
    }

    Text {
        visible: root.title !== ""
        Layout.fillWidth: true
        text: root.title
        color: Theme.text
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fsTitle
        font.weight: Font.DemiBold
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
    }

    Text {
        visible: root.text !== ""
        Layout.fillWidth: true
        Layout.maximumWidth: 420
        Layout.alignment: Qt.AlignHCenter
        text: root.text
        color: Theme.textMuted
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fsBody
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
    }

    RowLayout {
        id: actionsRow
        Layout.alignment: Qt.AlignHCenter
        spacing: Theme.s2
    }
}
