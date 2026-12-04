import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: dialog

    anchors.fill: parent
    z: 1000
    visible: App.loginState === "logged_out"
    color: Qt.rgba(0, 0, 0, 0.42)

    function begin(): void {
        App.begin_login()
    }

    // Keep the unauthenticated window modal; the user can explicitly quit below.
    MouseArea {
        anchors.fill: parent
        hoverEnabled: true
    }

    Rectangle {
        width: Math.min(440, dialog.width - 40)
        height: Math.min(540, dialog.height - 40)
        anchors.centerIn: parent
        radius: 12
        color: Theme.panelBg
        border.width: 1
        border.color: Theme.panelBorder

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 24
            spacing: 12

            Text {
                Layout.fillWidth: true
                text: "登录米家账号"
                color: Theme.panelText
                font.pixelSize: 21
                font.bold: true
                horizontalAlignment: Text.AlignHCenter
            }

            Text {
                Layout.fillWidth: true
                text: "使用米家 APP 扫描二维码"
                color: Theme.panelTextDim
                font.pixelSize: 13
                horizontalAlignment: Text.AlignHCenter
            }

            Rectangle {
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: Math.min(300, dialog.width - 100)
                Layout.preferredHeight: Math.min(300, dialog.width - 100)
                radius: 8
                color: "#ffffff"
                border.width: 1
                border.color: "#e7e8eb"

                Image {
                    anchors.fill: parent
                    anchors.margins: 16
                    source: App.loginQrUrl
                    visible: source !== ""
                    cache: false
                    smooth: false
                    fillMode: Image.PreserveAspectFit
                    sourceSize.width: width
                    sourceSize.height: height
                }

                BusyIndicator {
                    anchors.centerIn: parent
                    running: visible
                    visible: App.loginBusy && App.loginQrUrl === ""
                }

                Text {
                    anchors.centerIn: parent
                    width: parent.width - 32
                    text: "二维码将在这里显示"
                    color: "#777b83"
                    font.pixelSize: 12
                    horizontalAlignment: Text.AlignHCenter
                    visible: !App.loginBusy && App.loginQrUrl === ""
                }
            }

            Text {
                Layout.fillWidth: true
                Layout.minimumHeight: 42
                text: App.loginStatus
                color: App.loginBusy ? Theme.panelTextDim : Theme.palette.errorText
                font.pixelSize: 12
                wrapMode: Text.Wrap
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
            }

            Item { Layout.fillHeight: true }

            RowLayout {
                Layout.alignment: Qt.AlignHCenter
                spacing: 10

                Button {
                    text: "退出"
                    onClicked: Qt.quit()
                }

                Button {
                    text: App.loginQrUrl === "" ? "重试" : "重新获取二维码"
                    enabled: !App.loginBusy
                    onClicked: dialog.begin()
                }
            }
        }
    }
}
