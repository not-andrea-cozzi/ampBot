import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Style
import Components
import Pages

// Entry point di sviluppo per la Gallery (Fase 2). Non fa parte della app.
ApplicationWindow {
    id: win
    visible: true
    width: 1280
    height: 900
    minimumWidth: 960
    minimumHeight: 640
    title: "Gallery — ScariMusicBot"
    color: Theme.bg

    Component.onCompleted: {
        const args = Qt.application.arguments
        if (args.indexOf("--light") !== -1)
            Theme.mode = "light"
        else if (args.indexOf("--dark") !== -1)
            Theme.mode = "dark"
        else if (args.indexOf("--system") !== -1)
            Theme.mode = "system"

        if (args.indexOf("--tall") !== -1)
            win.height = 2200
    }

    onClosing: (close) => {
        close.accepted = false
        AppBridge.requestQuit()
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 48
            color: Theme.surface

            Rectangle {
                anchors.bottom: parent.bottom
                width: parent.width
                height: Theme.bw
                color: Theme.border
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: Theme.s3
                anchors.rightMargin: Theme.s3
                spacing: Theme.s2

                Text {
                    text: "Gallery"
                    color: Theme.text
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fsTitle
                    font.weight: Font.DemiBold
                }

                Text {
                    text: "tema: " + Theme.mode + " — scala: "
                          + (win.screen ? win.screen.devicePixelRatio.toFixed(2) : "1.00")
                    color: Theme.textDim
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fsCaption
                }

                Item {
                    Layout.fillWidth: true
                }

                AppButton {
                    text: Strings.light
                    variant: Theme.mode === "light" ? "primary" : "secondary"
                    onClicked: Theme.mode = "light"
                }
                AppButton {
                    text: Strings.dark
                    variant: Theme.mode === "dark" ? "primary" : "secondary"
                    onClicked: Theme.mode = "dark"
                }
                AppButton {
                    text: Strings.system
                    variant: Theme.mode === "system" ? "primary" : "secondary"
                    onClicked: Theme.mode = "system"
                }
            }
        }

        GalleryPage {
            Layout.fillWidth: true
            Layout.fillHeight: true
        }
    }
}
