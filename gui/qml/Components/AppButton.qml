import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Style

Button {
    id: control
    property string variant: "secondary" // primary | secondary | danger | ghost

    implicitHeight: Theme.controlH
    implicitWidth: Math.max(88, implicitContentWidth + leftPadding + rightPadding)
    leftPadding: Theme.s4
    rightPadding: Theme.s4
    topPadding: 0
    bottomPadding: 0
    spacing: Theme.s2
    focusPolicy: Qt.StrongFocus
    font.family: Theme.fontFamily
    font.pixelSize: Theme.fsBody
    font.weight: variant === "primary" ? Font.DemiBold : Font.Medium
    icon.color: control._fg()

    function _bg() {
        if (!enabled)
            return Theme.surfaceRaised
        switch (variant) {
        case "primary":
            return down || hovered ? Theme.accentHover : Theme.accent
        case "danger":
            return down || hovered ? Qt.alpha(Theme.danger, 0.16) : "transparent"
        case "ghost":
            return down || hovered ? Theme.surfaceHover : "transparent"
        default:
            return down || hovered ? Theme.surfaceHover : Theme.surface
        }
    }

    function _fg() {
        if (!enabled)
            return Theme.textDim
        if (variant === "primary")
            return Theme.accentText
        if (variant === "danger")
            return Theme.danger
        return Theme.text
    }

    function _bd() {
        if (variant === "primary" || variant === "ghost")
            return "transparent"
        if (variant === "danger")
            return Qt.alpha(Theme.danger, 0.6)
        return Theme.borderStrong
    }

    contentItem: RowLayout {
        spacing: Theme.s2

        Icon {
            visible: control.icon.source.toString() !== ""
            source: control.icon.source
            color: control.icon.color
            size: 16
        }

        Text {
            Layout.fillWidth: true
            text: control.text
            font: control.font
            color: control._fg()
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
    }

    background: Rectangle {
        radius: Theme.rControl
        color: control._bg()
        border.width: Theme.bw
        border.color: control._bd()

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
