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
    property int contentHeight: 120
    property alias text: area.text
    property alias placeholderText: area.placeholderText
    property alias readOnly: area.readOnly
    property alias wrapMode: area.wrapMode

    spacing: Theme.s1
    implicitWidth: 320

    Text {
        visible: root.label !== ""
        Layout.fillWidth: true
        text: root.label
        color: Theme.textMuted
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fsLabel
        elide: Text.ElideRight
    }

    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: root.contentHeight
        radius: Theme.rControl
        color: area.enabled ? Theme.surface : Theme.surfaceRaised
        border.width: Theme.bw
        border.color: root.invalid
                      ? Theme.danger
                      : (area.activeFocus ? Theme.accent : Theme.borderStrong)

        ScrollView {
            id: scroll
            anchors.fill: parent
            anchors.margins: Theme.bw
            clip: true
            contentWidth: availableWidth
            ScrollBar.vertical.policy: ScrollBar.AsNeeded
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

            TextArea {
                id: area
                width: scroll.availableWidth
                padding: Theme.s2
                color: enabled ? Theme.text : Theme.textDim
                placeholderTextColor: Theme.textDim
                selectionColor: Theme.selection
                selectedTextColor: Theme.text
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fsBody
                wrapMode: TextArea.Wrap
                background: null
            }
        }

        Rectangle {
            anchors.fill: parent
            anchors.margins: -2
            radius: Theme.rControl + 2
            color: "transparent"
            border.width: 2
            border.color: Theme.focusRing
            visible: area.activeFocus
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
