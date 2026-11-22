import QtQuick
import QtQuick.Layouts
import Style

Rectangle {
    id: root
    property string text: ""
    property string tone: "info" // info | success | warning | danger
    property string actionText: ""
    property string iconSource: ""

    signal actionClicked()

    readonly property color toneColor: {
        switch (tone) {
        case "success": return Theme.success
        case "warning": return Theme.warning
        case "danger": return Theme.danger
        default: return Theme.info
        }
    }

    implicitHeight: Math.max(44, content.implicitHeight + 2 * Theme.s3)
    radius: Theme.rControl
    color: Qt.alpha(toneColor, Theme.dark ? 0.14 : 0.10)
    border.width: Theme.bw
    border.color: Qt.alpha(toneColor, 0.45)

    RowLayout {
        id: content
        anchors.fill: parent
        anchors.margins: Theme.s3
        spacing: Theme.s3

        Icon {
            visible: root.iconSource !== ""
            source: root.iconSource
            color: root.toneColor
            size: 18
        }

        Text {
            Layout.fillWidth: true
            text: root.text
            color: Theme.text
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fsBody
            wrapMode: Text.Wrap
        }

        AppButton {
            visible: root.actionText !== ""
            text: root.actionText
            variant: "ghost"
            onClicked: root.actionClicked()
        }
    }
}
