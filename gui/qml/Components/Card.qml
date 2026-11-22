import QtQuick
import QtQuick.Layouts
import Style

Rectangle {
    id: card
    property string title: ""
    property string subtitle: ""
    property int padding: Theme.s5
    default property alias content: body.data

    color: Theme.surface
    radius: Theme.rCard
    border.width: Theme.bw
    border.color: Theme.border
    clip: true
    implicitWidth: 0
    implicitHeight: column.implicitHeight + 2 * padding

    ColumnLayout {
        id: column
        anchors.fill: parent
        anchors.margins: card.padding
        spacing: Theme.s4

        ColumnLayout {
            visible: card.title !== "" || card.subtitle !== ""
            Layout.fillWidth: true
            spacing: Theme.s1

            Text {
                visible: card.title !== ""
                Layout.fillWidth: true
                text: card.title
                color: Theme.text
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fsTitle
                font.weight: Font.DemiBold
                elide: Text.ElideRight
            }

            Text {
                visible: card.subtitle !== ""
                Layout.fillWidth: true
                text: card.subtitle
                color: Theme.textMuted
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fsCaption
                wrapMode: Text.Wrap
            }
        }

        Rectangle {
            visible: card.title !== "" || card.subtitle !== ""
            Layout.fillWidth: true
            implicitHeight: Theme.bw
            color: Theme.border
        }

        ColumnLayout {
            id: body
            Layout.fillWidth: true
            spacing: Theme.s3
        }
    }
}
