import QtQuick
import calamares.slideshow 1.0

Presentation {
    id: slides
    Slide {
        anchors.fill: parent
        Guide {
            anchors.fill: parent
            active: slides.activatedInCalamares
        }
    }
}
