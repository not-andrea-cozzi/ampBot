import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Style

Button {
    id: control
    property string iconName: ""
    property bool active: false
    property bool collapsed: false

    implicitHeight: Theme.controlH
    implicitWidth: collapsed ? 40 : 160
    leftPadding: collapsed ? 0 : Theme.s3
    rightPadding: collapsed ? 0 : Theme.s3
    topPadding: 0
    bottomPadding: 0
    focusPolicy: Qt.StrongFocus
    font.family: Theme.fontFamily
    font.pixelSize: Theme.fsBody
    font.weight: active ? Font.DemiBold : Font.Medium

    ToolTip.visible: collapsed && hovered
    ToolTip.text: text
    ToolTip.delay: 400

    contentItem: RowLayout {
        spacing: Theme.s3

        Icon {
            visible: control.iconName !== ""
            source: control.iconName !== ""
                    ? Qt.resolvedUrl("../../assets/icons/" + control.iconName + ".svg")
                    : ""
            color: control.active ? Theme.accent : (control.hovered ? Theme.text : Theme.textMuted)
            size: 18
        }

        Text {
            visible: !control.collapsed
            Layout.fillWidth: true
            text: control.text
            color: control.active ? Theme.text : (control.enabled ? Theme.textMuted : Theme.textDim)
            font: control.font
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
    }

    background: Rectangle {
        radius: Theme.rControl
        color: control.active
               ? Theme.selection
               : (control.hovered ? Theme.surfaceHover : "transparent")

        Rectangle {
            visible: control.active
            width: 3
            height: parent.height - 2 * Theme.s2
            radius: 2
            color: Theme.accent
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
        }

        Rectangle {
            anchors.fill: parent
            anchors.margins: -2
            radius: Theme.rControl + 2
            color: "transparent"
            border.width: 2
            border.color: Theme.focusRing
            visible: control.visualFocus
        }
    }
}
