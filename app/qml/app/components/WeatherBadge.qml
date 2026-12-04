import QtQuick
import QtQuick.Controls

Item {
    id: badge
    objectName: "weatherBadge"
    property real uiScale: 1
    property bool alignRight: false
    readonly property var weather: typeof App.weather !== "undefined" ? App.weather : null
    width: 340 * uiScale
    height: 62 * uiScale

    Button {
        objectName: "weatherLocationButton"
        anchors.fill: parent
        padding: 0
        Accessible.name: "天气与地区设置"
        onClicked: locationDialog.open()
        background: Rectangle { radius: 10 * badge.uiScale; color: parent.hovered ? "#16ffffff" : "transparent" }
        contentItem: Column {
            spacing: 3 * badge.uiScale
            Text {
                objectName: "homeWeatherSummary"
                width: badge.width
                elide: Text.ElideRight
                horizontalAlignment: badge.alignRight ? Text.AlignRight : Text.AlignLeft
                text: badge.weather && badge.weather.locationLabel.length
                      ? badge.weather.temperature + "  " + (badge.weather.busy ? "更新中" : badge.weather.condition)
                      : "设置天气地区 ›"
                color: "#ffffff"
                font.family: "Microsoft YaHei UI"
                font.pixelSize: 22 * badge.uiScale
                font.weight: Font.DemiBold
            }
            Text {
                width: badge.width
                horizontalAlignment: badge.alignRight ? Text.AlignRight : Text.AlignLeft
                text: badge.weather && badge.weather.locationLabel.length
                      ? badge.weather.locationLabel + (badge.weather.status.length ? " · " + badge.weather.status : "")
                      : "按城市或区县地址显示天气"
                elide: Text.ElideRight
                color: "#d7e8f7"
                font.pixelSize: 11 * badge.uiScale
            }
        }
    }

    Popup {
        id: locationDialog
        objectName: "weatherLocationDialog"
        parent: Overlay.overlay
        x: (parent.width - width) / 2
        y: (parent.height - height) / 2
        width: Math.min(440, parent.width - 40)
        height: Math.min(500, parent.height - 40)
        padding: 22
        modal: true
        focus: true
        background: Rectangle { radius: 18; color: "#fcfcfe"; border.color: "#d7deea" }
        Column {
            anchors.fill: parent
            spacing: 12
            Text { text: "天气地区"; color: "#2d394b"; font.pixelSize: 20; font.bold: true }
            Text { width: parent.width; text: "支持中文城市、区县名，例如：海淀区、四川 成都 武侯区。乡镇或街道可填写经纬度。"; wrapMode: Text.WordWrap; color: "#687589"; font.pixelSize: 12 }
            Row {
                width: parent.width
                spacing: 8
                TextField {
                    id: locationQuery
                    objectName: "weatherLocationQuery"
                    width: parent.width - 80
                    placeholderText: "城市或区县名称"
                    maximumLength: 100
                    onAccepted: if (badge.weather) badge.weather.search(text)
                }
                Button {
                    objectName: "searchWeatherLocationButton"
                    text: "搜索"
                    width: 72
                    enabled: badge.weather && !badge.weather.searchBusy
                    onClicked: badge.weather.search(locationQuery.text)
                }
            }
            Text { width: parent.width; wrapMode: Text.WordWrap; text: badge.weather ? badge.weather.searchStatus : "天气服务暂不可用"; color: "#687589"; font.pixelSize: 12 }
            ListView {
                objectName: "weatherLocationResults"
                width: parent.width
                height: Math.max(70, locationDialog.availableHeight - 290)
                clip: true
                model: badge.weather ? badge.weather.results : []
                spacing: 6
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { }
                delegate: Button {
                    required property var modelData
                    required property int index
                    width: ListView.view.width
                    text: modelData.label
                    implicitHeight: Math.max(40, contentItem.implicitHeight + 16)
                    contentItem: Text { text: parent.text; width: parent.width; wrapMode: Text.WordWrap; color: "#42536b"; font.pixelSize: 12 }
                    onClicked: if (badge.weather.selectLocation(index)) locationDialog.close()
                }
            }
            Text {
                width: parent.width
                text: badge.weather ? (badge.weather.updated.length ? "数据时间：" + badge.weather.updated + "（当地时间）" : badge.weather.status) : ""
                wrapMode: Text.WordWrap; color: "#687589"; font.pixelSize: 11
            }
            Text { width: parent.width; text: "天气：Open-Meteo · 中国地名：City Geo 中文索引\n全球地名：GeoNames；内置索引为随应用附带的地区快照"; wrapMode: Text.WordWrap; color: "#8792a3"; font.pixelSize: 10 }
            Row {
                spacing: 10
                Button { text: "刷新天气"; enabled: badge.weather && !badge.weather.busy && badge.weather.locationLabel.length > 0; onClicked: badge.weather.refresh() }
                Button { objectName: "weatherCoordinatesButton"; text: "填写经纬度"; onClicked: coordinateDialog.open() }
                Button { text: "关闭"; onClicked: locationDialog.close() }
            }
        }
    }
    Dialog {
        id: coordinateDialog
        objectName: "weatherCoordinatesDialog"
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(390, parent.width-40)
        title: "自定义天气地区"
        modal: true
        standardButtons: Dialog.NoButton
        contentItem: Column {
            spacing: 12
            TextField { id: coordinateName; width: parent.width; placeholderText: "地区名称（可选）"; maximumLength: 100 }
            TextField { id: coordinateLatitude; objectName: "weatherLatitude"; width: parent.width; placeholderText: "纬度 −90～90，例如 39.90"; validator: DoubleValidator { bottom: -90; top: 90; decimals: 6; notation: DoubleValidator.StandardNotation } }
            TextField { id: coordinateLongitude; objectName: "weatherLongitude"; width: parent.width; placeholderText: "经度 −180～180，例如 116.40"; validator: DoubleValidator { bottom: -180; top: 180; decimals: 6; notation: DoubleValidator.StandardNotation } }
            Text { width: parent.width; text: "使用 WGS-84 经纬度获取天气，无需定位权限。"; wrapMode: Text.WordWrap; color: "#687589"; font.pixelSize: 11 }
            Text { width: parent.width; text: badge.weather ? badge.weather.searchStatus : ""; wrapMode: Text.WordWrap; color: "#687589"; font.pixelSize: 11 }
            Row {
                spacing: 12
                Button { text: "使用此位置"; onClicked: {
                    if (badge.weather && badge.weather.setCoordinates(coordinateName.text, coordinateLatitude.text, coordinateLongitude.text)) {
                        coordinateDialog.close(); locationDialog.close()
                    }
                } }
                Button { text: "取消"; onClicked: coordinateDialog.close() }
            }
        }
    }
}
