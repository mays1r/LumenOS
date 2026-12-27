import QtQuick

Rectangle {
    id: guide
    objectName: "lumen-guide"
    property bool active: true
    property int page: 0
    readonly property var chapters: [
        {
            picture: "aurora.png", heading: "Здесь всё твоё",
            detail: "Выбери обои, подбери цвет по картинке и реши, где будет панель задач.",
            key: "Win  +  I", action: "Настройки"
        },
        {
            picture: "tide.png", heading: "Нимб под рукой",
            detail: "Плеер, календарь и таймер открываются одним нажатием. Перенеси Нимб вверх или вниз.",
            key: "Win  +  N", action: "Нимб"
        },
        {
            picture: "coast.png", heading: "Быстрый доступ",
            detail: "Подключись к Wi-Fi. Проверь наушники и громкость, отрегулируй яркость экрана.",
            key: "Win  +  A", action: "Управление"
        },
        {
            picture: "aurora.png", heading: "Каждому окну своё место",
            detail: "Посмотри открытые окна сразу на всех рабочих пространствах и перенеси нужное мышью.",
            key: "Win  +  Tab", action: "Обзор"
        }
    ]
    readonly property var current: chapters[page]
    readonly property bool compact: height < 250 || width < 780
    color: "#0b182b"
    clip: true

    Timer {
        interval: 21000
        repeat: true
        running: guide.active
        onTriggered: guide.page = (guide.page + 1) % guide.chapters.length
    }
    Image {
        anchors.fill: parent
        source: guide.current.picture
        asynchronous: true
        retainWhileLoading: true
        cache: false
        sourceSize.width: Math.min(Math.max(parent.width, 960), 1680)
        fillMode: Image.PreserveAspectCrop
        horizontalAlignment: Image.AlignRight
    }
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0.0; color: "#fc091529" }
            GradientStop { position: 0.40; color: "#e00b182d" }
            GradientStop { position: 0.76; color: "#32091b36" }
            GradientStop { position: 1.0; color: "#00081728" }
        }
    }
    Column {
        width: parent.width * (guide.compact ? 0.60 : 0.52)
        anchors.left: parent.left
        anchors.leftMargin: parent.width * 0.062
        anchors.verticalCenter: parent.verticalCenter
        spacing: guide.compact ? 8 : 16
        Text {
            visible: guide.height > 184
            text: "LUMENOS   /   " + String(guide.page + 1).padStart(2, "0") + "    ·    04"
            font.family: "Inter"
            font.pixelSize: guide.compact ? 11 : 13
            font.weight: Font.DemiBold
            font.letterSpacing: 2.5
            color: "#acdffa"
        }
        Text {
            text: guide.current.heading
            width: parent.width
            font.family: "Inter"
            font.pixelSize: guide.compact ? 25 : Math.min(48, guide.width * 0.042)
            font.weight: Font.DemiBold
            font.letterSpacing: -0.9
            minimumPixelSize: 18
            fontSizeMode: Text.HorizontalFit
            elide: Text.ElideRight
            color: "#fafcff"
        }
        Text {
            visible: guide.height >= 148
            text: guide.current.detail
            width: parent.width * 0.92
            wrapMode: Text.WordWrap
            font.family: "Inter"
            font.pixelSize: guide.compact ? 14 : 17
            lineHeight: 1.19
            color: "#d0deee"
        }
        Row {
            spacing: 15
            visible: guide.height >= 90
            Rectangle {
                color: "#a8dcff"
                width: keys.implicitWidth + 32
                height: guide.compact ? 29 : 38
                radius: 10
                Text {
                    id: keys
                    anchors.centerIn: parent
                    text: guide.current.key
                    color: "#0b2139"
                    font.family: "Inter"
                    font.pixelSize: guide.compact ? 13 : 15
                    font.weight: Font.DemiBold
                }
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                color: "#f1f7ff"
                font.family: "Inter"
                font.pixelSize: guide.compact ? 13 : 16
                text: guide.current.action
            }
        }
    }
}
