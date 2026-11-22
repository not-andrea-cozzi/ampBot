import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Style

ColumnLayout {
    id: root
    property string label: ""
    property string hint: ""
    property bool invalid: false
    property string errorText: ""
    property alias text: field.text
    property alias placeholderText: field.placeholderText
    property alias echoMode: field.echoMode
    property alias readOnly: field.readOnly
    property alias inputMethodHints: field.inputMethodHints
    property alias validator: field.validator
    property alias maximumLength: field.maximumLength
    property alias selectByMouse: field.selectByMouse

    signal accepted()

    spacing: Theme.s1
    implicitWidth: 260

    Text {
        visible: root.label !== ""
        Layout.fillWidth: true
        text: root.label
        color: Theme.textMuted
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fsLabel
        elide: Text.ElideRight
    }

    TextField {
        id: field
        Layout.fillWidth: true
        implicitHeight: Theme.controlH
        leftPadding: Theme.s3
        rightPadding: Theme.s3
        color: enabled ? Theme.text : Theme.textDim
        placeholderTextColor: Theme.textDim
        selectionColor: Theme.selection
        selectedTextColor: Theme.text
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fsBody
        selectByMouse: true
        onAccepted: root.accepted()

        background: Rectangle {
            radius: Theme.rControl
            color: field.enabled ? Theme.surface : Theme.surfaceRaised
            border.width: Theme.bw
            border.color: root.invalid
                          ? Theme.danger
                          : (field.activeFocus ? Theme.accent : Theme.borderStrong)

            Rectangle {
                anchors.fill: parent
                anchors.margins: -2
                radius: Theme.rControl + 2
                color: "transparent"
                border.width: 2
                border.color: Theme.focusRing
                visible: field.activeFocus
            }
        }
    }

    Text {
        visible: root.errorText !== ""
        Layout.fillWidth: true
        text: root.errorText
        color: Theme.danger
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fsCaption
        wrapMode: Text.Wrap
    }

    Text {
        visible: root.hint !== "" && root.errorText === ""
        Layout.fillWidth: true
        text: root.hint
        color: Theme.textDim
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fsCaption
        wrapMode: Text.Wrap
    }
}
