import Quickshell
import QtQuick

PanelWindow {
    anchors {
        top: true
        left: false
        right: false
    }

    implicitHeight: 36
    implicitWidth: 200
    color: "#1e1e2e"

    Text {
        anchors.centerIn: parent
        text: "Hello from Quickshell"
        color: "#cdd6f4"
        font.pixelSize: 14
    }
}
