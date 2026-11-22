import QtQuick
import QtQuick.Layouts
import Style
import Components
import QtQuick.Controls

// Pagina Activity: coda job + dettaglio traccia del job selezionato.
ScrollView {
    id: root
    ColumnLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: Theme.s4

        SectionHeader {
            title: "Attivita'"
            description: "Coda di esecuzione e stato dei job."
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.s2
            AppButton {
                text: "Pulisci completati"
                variant: "ghost"
                onClicked: Jobs.clear_finished()
                Layout.fillWidth: true
            }
            Item { Layout.fillWidth: true }
        }

        SplitView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            orientation: Qt.Horizontal

            ColumnLayout {
                Layout.fillWidth: true
                Layout.preferredWidth: 420
                spacing: Theme.s2
                Text {
                    text: "Coda (" + Jobs.jobs.rowCount() + " job)"
                    color: Theme.textMuted
                    font.pixelSize: Theme.fsCaption
                }
                ListView {
                    id: jobList
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    model: Jobs.jobs
                    delegate: Rectangle {
                        width: ListView.view.width
                        implicitHeight: 56
                        color: (model.state === "running") ? Theme.selection : (model.state === "done" ? Qt.alpha(Theme.success, 0.08) : (model.state === "failed" ? Qt.alpha(Theme.danger, 0.08) : "transparent"))
                        border.width: Theme.bw
                        border.color: Theme.border
                        radius: Theme.rControl
                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: Theme.s3
                            spacing: Theme.s1
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Theme.s2
                                Text {
                                    text: model.title
                                    color: Theme.text
                                    font.pixelSize: Theme.fsBody
                                    elide: Text.ElideRight
                                }
                                Badge {
                                    text: model.state
                                    tone: model.state === "done" ? "success" : (model.state === "failed" ? "danger" : (model.state === "running" ? "info" : "neutral"))
                                }
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Theme.s2
                                Text {
                                    text: (model.total > 0 ? model.done + "/" + model.total : "-")
                                    color: Theme.textMuted
                                    font.pixelSize: Theme.fsCaption
                                }
                                ProgressBar {
                                    visible: model.total > 0
                                    Layout.preferredWidth: 120
                                    value: model.total > 0 ? model.done / model.total : 0
                                }
                                Text {
                                    text: model.message
                                    color: Theme.textDim
                                    font.pixelSize: Theme.fsCaption
                                    elide: Text.ElideRight
                                }
                            }
                        }
                        MouseArea {
                            anchors.fill: parent
                            onClicked: jobList.currentIndex = index
                        }
                    }
                    currentIndex: 0
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredWidth: 340
                color: Theme.surface
                border.width: Theme.bw
                border.color: Theme.border
                radius: Theme.rCard
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: Theme.s5
                    spacing: Theme.s4
                    Text {
                        text: jobList.currentIndex >= 0 && jobList.currentModel ? jobList.currentModel.title : "Seleziona un elemento..."
                        color: Theme.text
                        font.pixelSize: Theme.fsTitle
                        font.weight: Font.DemiBold
                        elide: Text.ElideRight
                    }
                    ListView {
                        id: trackList
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        model: jobList.currentIndex >= 0 && jobList.currentModel ? Jobs.tracks_for(jobList.currentModel.jobId) : null
                        delegate: Rectangle {
                            width: ListView.view.width
                            implicitHeight: 44
                            color: model.state === "error" ? Qt.alpha(Theme.danger, 0.08) : "transparent"
                            border.width: Theme.bw
                            border.color: Theme.border
                            ColumnLayout {
                                anchors.fill: parent
                                anchors.margins: Theme.s2
                                spacing: Theme.s1
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: Theme.s2
                                    Text {
                                        text: model.title
                                        color: Theme.text
                                        font.pixelSize: Theme.fsBody
                                        elide: Text.ElideRight
                                    }
                                    Badge {
                                        text: model.state
                                        tone: model.state === "done" ? "success" : (model.state === "error" ? "danger" : "info")
                                    }
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: Theme.s2
                                    Text {
                                        text: model.stage
                                        color: Theme.textMuted
                                        font.pixelSize: Theme.fsCaption
                                    }
                                    Text {
                                        text: model.error
                                        color: Theme.danger
                                        font.pixelSize: Theme.fsCaption
                                        elide: Text.ElideRight
                                        visible: model.error !== ""
                                    }
                                }
                            }
                        }
                    }
                    Text {
                        visible: jobList.currentIndex < 0 || trackList.count === 0
                        text: "Seleziona un job per vedere il dettaglio per traccia."
                        color: Theme.textDim
                        font.pixelSize: Theme.fsCaption
                        Layout.alignment: Qt.AlignCenter
                    }
                }
            }
        }
    }
}
