import QtQuick
import QtQuick.Layouts
import io.calamares.core 1.0
import io.calamares.ui 1.0

Rectangle {
    id: rail
    color: "#101c32"
    implicitHeight: 44
    height: 44
    width: parent ? parent.width : implicitWidth
    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 9
        anchors.rightMargin: 8
        spacing: 3
        Image {
            source: "lumen.svg"
            Layout.preferredWidth: 25
            Layout.preferredHeight: 25
            sourceSize: Qt.size(36, 36)
            Layout.rightMargin: 6
        }
        Repeater {
            model: ViewManager
            Rectangle {
                required property int index
                required property string display
                readonly property bool current: ViewManager.currentStepIndex === index
                Layout.fillWidth: true
                Layout.preferredWidth: current ? 154 : 110
                Layout.preferredHeight: 30
                radius: 9
                color: current ? "#a8dcff" : "transparent"
                Text {
                    anchors.fill: parent
                    anchors.margins: 2
                    text: parent.display
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                    minimumPixelSize: 10
                    fontSizeMode: Text.HorizontalFit
                    font.family: "Inter"
                    font.pixelSize: 13
                    font.weight: parent.current ? Font.DemiBold : Font.Medium
                    color: parent.current ? "#102039" : "#c1d4ee"
                }
            }
        }
    }
}
