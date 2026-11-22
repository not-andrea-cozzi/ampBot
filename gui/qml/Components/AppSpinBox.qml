import QtQuick
import QtQuick.Controls.Basic
import Style

SpinBox {
    id: control
    property bool invalid: false

    implicitHeight: Theme.controlH
    implicitWidth: 120
    editable: true
    focusPolicy: Qt.StrongFocus
    font.family: Theme.fontFamily
    font.pixelSize: Theme.fsBody

    palette.text: enabled ? Theme.text : Theme.textDim
    palette.window: Theme.surface
    palette.base: Theme.surface
    palette.button: Theme.surfaceRaised
    palette.buttonText: Theme.text
    palette.highlight: Theme.accent
    palette.highlightedText: Theme.accentText
    palette.placeholderText: Theme.textDim

    background: Rectangle {
        radius: Theme.rControl
        color: control.enabled ? Theme.surface : Theme.surfaceRaised
        border.width: Theme.bw
        border.color: control.invalid
                      ? Theme.danger
                      : (control.activeFocus ? Theme.accent : Theme.borderStrong)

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

    up.indicator: Rectangle {
        x: control.width - width
        y: 0
        width: 24
        height: control.height / 2
        color: control.up.pressed ? Theme.surfaceHover : "transparent"

        Text {
            anchors.centerIn: parent
            text: "+"
            color: control.enabled ? Theme.textMuted : Theme.textDim
            font.family: Theme.fontFamily
            font.pixelSize: 14
        }
    }

    down.indicator: Rectangle {
        x: control.width - width
        y: control.height / 2
        width: 24
        height: control.height / 2
        color: control.down.pressed ? Theme.surfaceHover : "transparent"

        Text {
            anchors.centerIn: parent
            text: "−"
            color: control.enabled ? Theme.textMuted : Theme.textDim
            font.family: Theme.fontFamily
            font.pixelSize: 14
        }
    }
}
