import QtQuick
import QtQuick.Layouts
import Style

Rectangle {
    id: root
    property string message: ""
    property string level: "info" // info | success | warning | danger
    property string activeText: ""
    property int activeDone: 0
    property int activeTotal: 0
    property int queued: 0

    signal openActivity()

    readonly property color levelColor: {
        switch (level) {
        case "success": return Theme.success
        case "warning": return Theme.warning
        case "danger": return Theme.danger
        default: return Theme.info
        }
    }

    implicitHeight: Theme.statusBarH
    color: Theme.surfaceRaised

    Rectangle {
        anchors.top: parent.top
        width: parent.width
        height: Theme.bw
        color: Theme.border
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Theme.s3
        anchors.rightMargin: Theme.s3
        spacing: Theme.s2

        Rectangle {
            implicitWidth: 7
            implicitHeight: 7
            radius: 3.5
            color: root.levelColor
        }

        Text {
            Layout.fillWidth: true
            text: root.message
            color: Theme.textMuted
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fsCaption
            elide: Text.ElideRight
        }

        Text {
            visible: root.activeText !== ""
            text: root.activeText
            color: Theme.textMuted
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fsCaption
            elide: Text.ElideRight
        }

        ProgressBar {
            visible: root.activeTotal > 0
            Layout.preferredWidth: 90
            value: root.activeTotal > 0 ? root.activeDone / root.activeTotal : 0
        }

        Text {
            visible: root.queued > 0
            text: root.queued + " in coda"
            color: Theme.textDim
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fsCaption
        }
    }

    TapHandler {
        onTapped: root.openActivity()
    }

    HoverHandler {
        cursorShape: Qt.PointingHandCursor
    }
}
