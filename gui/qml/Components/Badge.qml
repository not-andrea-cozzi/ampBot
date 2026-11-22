import QtQuick
import QtQuick.Layouts
import Style

Rectangle {
    id: root
    property string text: ""
    property string tone: "neutral" // neutral | success | warning | danger | info

    readonly property color toneColor: {
        switch (tone) {
        case "success": return Theme.success
        case "warning": return Theme.warning
        case "danger": return Theme.danger
        case "info": return Theme.info
        default: return Theme.textMuted
        }
    }

    implicitWidth: row.implicitWidth + 2 * Theme.s2
    implicitHeight: 22
    radius: height / 2
    color: Qt.alpha(toneColor, Theme.dark ? 0.18 : 0.12)
    border.width: Theme.bw
    border.color: Qt.alpha(toneColor, 0.45)

    RowLayout {
        id: row
        anchors.fill: parent
        anchors.leftMargin: Theme.s2
        anchors.rightMargin: Theme.s2
        spacing: Theme.s1

        Rectangle {
            implicitWidth: 6
            implicitHeight: 6
            radius: 3
            color: root.toneColor
        }

        Text {
            text: root.text
            color: root.toneColor
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fsCaption
            font.weight: Font.Medium
            elide: Text.ElideRight
        }
    }
}
