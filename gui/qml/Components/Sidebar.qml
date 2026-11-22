import QtQuick
import QtQuick.Layouts
import Style

Rectangle {
    id: root
    property var model: []
    property string current: ""
    property bool collapsed: false

    signal navigate(string id)

    implicitWidth: collapsed ? Theme.sidebarWCollapsed : Theme.sidebarW
    color: Theme.sidebar

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.s2
        spacing: Theme.s2

        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: Theme.s2
            Layout.rightMargin: Theme.s2
            spacing: Theme.s2

            Icon {
                source: Qt.resolvedUrl("../../assets/icons/activity.svg")
                color: Theme.accent
                size: 20
            }

            Text {
                visible: !root.collapsed
                Layout.fillWidth: true
                text: "ScariMusicBot"
                color: Theme.text
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fsTitle
                font.weight: Font.DemiBold
                elide: Text.ElideRight
            }
        }

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: Theme.bw
            color: Theme.border
        }

        Repeater {
            model: root.model

            delegate: ColumnLayout {
                id: section
                required property var modelData

                Layout.fillWidth: true
                spacing: Theme.s1

                Text {
                    visible: !root.collapsed
                    Layout.fillWidth: true
                    Layout.leftMargin: Theme.s2
                    text: section.modelData.section
                    color: Theme.textDim
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fsCaption
                    font.weight: Font.DemiBold
                    elide: Text.ElideRight
                }

                Repeater {
                    model: section.modelData.items

                    delegate: NavItem {
                        required property var modelData

                        Layout.fillWidth: true
                        text: modelData.label
                        iconName: modelData.icon
                        active: root.current === modelData.id
                        collapsed: root.collapsed
                        onClicked: root.navigate(modelData.id)
                    }
                }
            }
        }

        Item {
            Layout.fillHeight: true
        }

        AppButton {
            Layout.fillWidth: true
            text: root.collapsed ? "»" : "«"
            variant: "ghost"
            onClicked: root.collapsed = !root.collapsed
        }
    }
}
