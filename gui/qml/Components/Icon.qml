import QtQuick
import QtQuick.Effects
import Style

// Icona monocromatica (SVG) colorata a runtime.
Item {
    id: root
    property string source: ""
    property color color: Theme.textMuted
    property int size: 16

    implicitWidth: size
    implicitHeight: size

    Image {
        id: image
        anchors.fill: parent
        source: root.source
        sourceSize: Qt.size(root.size, root.size)
        fillMode: Image.PreserveAspectFit
    }

    MultiEffect {
        anchors.fill: parent
        source: image
        colorization: 1
        colorizationColor: root.color
        visible: image.status === Image.Ready
    }
}
