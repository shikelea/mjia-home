import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Presentation only: the shell owns navigation, draft guards and dialogs.
Rectangle {
    id: panel
    property var viewSource: null
    property real uiScale: 1
    signal switchRequested(string viewId)
    signal actionRequested(string operation)

    implicitHeight: content.implicitHeight + 28 * uiScale
    color: "#eb345f96"
    radius: 8 * uiScale
    border.width: 1
    border.color: "#30ffffff"

    function syncSelection() {
        const views = viewSource ? viewSource.views : []
        selector.currentIndex = views.findIndex(view => view.id === viewSource.currentViewId)
    }
    Component.onCompleted: syncSelection()
    Connections {
        target: panel.viewSource
        function onCurrentViewChanged() { panel.syncSelection() }
        function onViewsChanged() { panel.syncSelection() }
    }

    ColumnLayout {
        id: content
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 14 * panel.uiScale
        spacing: 8 * panel.uiScale

        RowLayout {
            Layout.fillWidth: true
            Text {
                text: "本地视图"
                color: "#ffffff"
                font.pixelSize: Math.max(12, 14 * panel.uiScale)
            }
            Item { Layout.fillWidth: true }
            ViewAction {
                Layout.fillWidth: false
                text: "重新载入"
                enabled: !!panel.viewSource
                onClicked: panel.actionRequested("reload")
            }
            Text {
                text: panel.viewSource && panel.viewSource.hasSavedPlan
                      ? panel.viewSource.views.length + " / " + panel.viewSource.maximumViews
                      : "尚未保存"
                color: "#d8e5f6"
                font.pixelSize: Math.max(12, 12 * panel.uiScale)
            }
        }
        ComboBox {
            id: selector
            objectName: "floorPlanViewSelector"
            Layout.fillWidth: true
            Layout.preferredHeight: Math.max(32, 34 * panel.uiScale)
            model: panel.viewSource ? panel.viewSource.views : []
            textRole: "name"
            valueRole: "id"
            enabled: !!panel.viewSource
            font.pixelSize: Math.max(12, 13 * panel.uiScale)
            Accessible.name: "当前本地视图"
            onActivated: {
                panel.switchRequested(currentValue)
                // A failed durable switch must also restore the visible choice.
                panel.syncSelection()
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8 * panel.uiScale
            ViewAction {
                objectName: "createFloorPlanViewButton"
                text: "另存为新视图"
                enabled: !!panel.viewSource
                         && panel.viewSource.views.length < panel.viewSource.maximumViews
                onClicked: panel.actionRequested("create")
            }
            ViewAction {
                objectName: "renameFloorPlanViewButton"
                text: "改名"
                enabled: !!panel.viewSource && !!panel.viewSource.currentViewId
                onClicked: panel.actionRequested("rename")
            }
            ViewAction {
                objectName: "deleteFloorPlanViewButton"
                text: "删除当前视图"
                enabled: !!panel.viewSource && panel.viewSource.hasSavedPlan
                onClicked: panel.actionRequested("delete")
            }
        }
        Text {
            objectName: "floorPlanViewStatus"
            Layout.fillWidth: true
            text: panel.viewSource ? panel.viewSource.status : ""
            wrapMode: Text.Wrap
            color: "#e0ebfa"
            font.pixelSize: Math.max(12, 12 * panel.uiScale)
        }
    }

    component ViewAction: Button {
        id: action
        Layout.fillWidth: true
        implicitHeight: Math.max(30, 32 * panel.uiScale)
        focusPolicy: Qt.StrongFocus
        Accessible.name: text
        contentItem: Text {
            text: action.text
            color: action.enabled ? "#ffffff" : "#99b4d6"
            font.pixelSize: Math.max(12, 13 * panel.uiScale)
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            color: action.down ? "#30ffffff" : action.hovered ? "#20ffffff" : "#0cffffff"
            radius: 4 * panel.uiScale
            border.width: action.activeFocus ? 1 : 0
            border.color: "#b3ffffff"
            Behavior on color { ColorAnimation { duration: 120 } }
        }
    }
}
