import QtQuick
import QtQuick.Controls.Basic
import Style

CheckBox {
    id: control
    property bool invalid: false

    implicitHeight: Theme.controlH
    spacing: Theme.s2
    padding: 0
    font.family: Theme.fontFamily
    font.pixelSize: Theme.fsBody
    focusPolicy: Qt.StrongFocus

    indicator: Rectangle {
        implicitWidth: 18
        implicitHeight: 18
        x: control.leftPadding
        y: (control.height - height) / 2
        radius: 4
        color: control.checked ? Theme.accent : Theme.surface
        border.width: Theme.bw
        border.color: control.invalid
                      ? Theme.danger
                      : (control.activeFocus ? Theme.accent : Theme.borderStrong)

        Text {
            anchors.centerIn: parent
            visible: control.checked
            text: "✓"
            color: Theme.accentText
            font.family: Theme.fontFamily
            font.pixelSize: 12
            font.weight: Font.Bold
        }

        Rectangle {
            anchors.fill: parent
            anchors.margins: -2
            radius: 6
            color: "transparent"
            border.width: 2
            border.color: Theme.focusRing
            visible: control.visualFocus
        }
    }

    contentItem: Text {
        leftPadding: control.indicator.width + control.spacing
        text: control.text
        width: Math.max(0, control.width - control.indicator.width - control.spacing)
        color: control.enabled ? Theme.text : Theme.textDim
        font: control.font
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
}
