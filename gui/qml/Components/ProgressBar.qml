import QtQuick
import QtQuick.Controls.Basic as Basic
import Style

Basic.ProgressBar {
    id: control

    implicitHeight: 6

    background: Rectangle {
        implicitHeight: 6
        radius: 3
        color: Theme.surfaceHover
    }

    contentItem: Item {
        implicitHeight: 6

        Rectangle {
            visible: !control.indeterminate
            width: control.visualPosition * parent.width
            height: parent.height
            radius: 3
            color: Theme.accent
        }

        Rectangle {
            id: indeterminateBar
            visible: control.indeterminate
            width: Math.max(24, parent.width * 0.32)
            height: parent.height
            radius: 3
            color: Theme.accent

            NumberAnimation on x {
                from: -indeterminateBar.width
                to: indeterminateBar.parent.width
                duration: 1200
                loops: Animation.Infinite
                running: control.indeterminate && control.visible
            }
        }
    }
}
