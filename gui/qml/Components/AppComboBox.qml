import QtQuick
import QtQuick.Controls.Basic
import Style

ComboBox {
    id: control
    property bool invalid: false

    implicitHeight: Theme.controlH
    implicitWidth: 180
    leftPadding: Theme.s3
    rightPadding: Theme.s3
    font.family: Theme.fontFamily
    font.pixelSize: Theme.fsBody
    focusPolicy: Qt.StrongFocus

    palette.text: enabled ? Theme.text : Theme.textDim
    palette.window: Theme.surface
    palette.base: Theme.surface
    palette.button: Theme.surfaceRaised
    palette.buttonText: Theme.text
    palette.highlight: Theme.accent
    palette.highlightedText: Theme.accentText

    contentItem: Text {
        leftPadding: 0
        rightPadding: control.indicator.width + control.spacing
        text: control.displayText
        color: control.enabled ? Theme.text : Theme.textDim
        font: control.font
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }

    indicator: Text {
        x: control.width - width - Theme.s3
        y: (control.height - height) / 2
        text: "▾"
        color: control.enabled ? Theme.textMuted : Theme.textDim
        font.family: Theme.fontFamily
        font.pixelSize: 12
    }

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

    popup: Popup {
        id: popup
        y: control.height + Theme.s1
        width: control.width
        implicitHeight: Math.min(contentItem.implicitHeight + 2 * Theme.s1, 280)
        padding: Theme.s1

        background: Rectangle {
            color: Theme.surfaceRaised
            radius: Theme.rControl
            border.width: Theme.bw
            border.color: Theme.borderStrong
        }

        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: control.popup.visible ? control.delegateModel : null
            currentIndex: control.highlightedIndex
            ScrollIndicator.vertical: ScrollIndicator {}

            delegate: ItemDelegate {
                id: item
                required property var modelData

                width: ListView.view.width
                text: modelData
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fsBody
                palette.text: Theme.text
                palette.highlightedText: Theme.text

                background: Rectangle {
                    radius: Theme.rControl
                    color: item.highlighted ? Theme.selection : "transparent"
                }
            }
        }
    }
}
