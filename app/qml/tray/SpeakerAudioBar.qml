import QtQuick
import QtQuick.Controls

// Compact shared audio view: target/retry → transport → volume → status.
// The grid owns scrolling, so this header also fits a small work area.
Rectangle {
    id: bar
    required property var audio
    implicitHeight: 156
    radius: 10
    color: Theme.panelCard
    border.color: Theme.panelBorder

    component AudioButton: Button {
        id: button
        property bool busy: false
        implicitHeight: 30
        font.pixelSize: 12
        Accessible.name: text
        Accessible.description: busy ? "正在发送音箱命令" : ""
        contentItem: Text {
            text: button.text
            font: button.font
            color: button.enabled && !button.busy ? Theme.panelText : Theme.panelTextDim
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            radius: 7
            color: button.down || button.hovered ? Theme.panelBorder : "transparent"
            border.color: button.activeFocus ? Theme.accent : Theme.panelBorder
            border.width: button.activeFocus ? 2 : 1
        }
    }

    ComboBox {
        id: speakers
        objectName: "trayAudioSpeaker"
        x: 12; y: 10
        width: Math.max(0, parent.width - 84)
        height: 32
        model: bar.audio.speakers
        textRole: "label"
        valueRole: "did"
        currentIndex: {
            const selected = bar.audio.selectedDid
            return bar.audio.speakers.findIndex(s => s.did === selected)
        }
        Accessible.name: "选择要控制的音箱"
        onActivated: bar.audio.select_speaker(currentValue)
        indicator: Text {
            x: speakers.width - width - 10
            anchors.verticalCenter: parent.verticalCenter
            text: "▾"
            color: Theme.panelTextDim
            font.pixelSize: 14
        }
        contentItem: Text {
            leftPadding: 8
            rightPadding: 24
            text: speakers.displayText
            color: Theme.panelText
            font.pixelSize: 12
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
        background: Rectangle {
            radius: 7
            color: Theme.panelBg
            border.color: speakers.activeFocus ? Theme.accent : Theme.panelBorder
            border.width: speakers.activeFocus ? 2 : 1
        }
        delegate: ItemDelegate {
            id: choice
            required property var modelData
            required property int index
            width: speakers.width
            highlighted: speakers.highlightedIndex === index
            contentItem: Text {
                text: choice.modelData.label
                color: Theme.panelText
                font.pixelSize: 12
                elide: Text.ElideRight
                verticalAlignment: Text.AlignVCenter
            }
            background: Rectangle {
                color: choice.highlighted ? Theme.panelBorder : Theme.panelBg
            }
        }
        popup: Popup {
            y: speakers.height + 4
            width: speakers.width
            implicitHeight: Math.min(180, contentItem.implicitHeight + 8)
            padding: 4
            contentItem: ListView {
                clip: true
                implicitHeight: contentHeight
                model: speakers.popup.visible ? speakers.delegateModel : null
                currentIndex: speakers.highlightedIndex
                ScrollIndicator.vertical: ScrollIndicator {}
            }
            background: Rectangle {
                radius: 8
                color: Theme.panelBg
                border.color: Theme.panelBorder
            }
        }
    }
    AudioButton {
        objectName: "trayAudioRefresh"
        x: parent.width - width - 12; y: 10
        width: 52; height: 32
        text: bar.audio.loading ? "读取中" : "刷新"
        enabled: bar.audio.available && !bar.audio.loading
        Accessible.name: "刷新音频状态"
        onClicked: bar.audio.refresh()
    }
    Row {
        x: 12; y: 50
        spacing: 8
        AudioButton {
            objectName: "trayAudioPrevious"
            width: 64
            text: "上一首"
            busy: bar.audio.previousBusy
            enabled: bar.audio.canPrevious || busy
            onClicked: bar.audio.transport("previous")
        }
        AudioButton {
            objectName: "trayAudioMute"
            width: 84
            text: bar.audio.muted === true ? "取消静音" : "静音"
            busy: bar.audio.muteBusy
            enabled: bar.audio.canMute || busy
            onClicked: bar.audio.toggle_mute()
        }
        AudioButton {
            objectName: "trayAudioNext"
            width: 64
            text: "下一首"
            busy: bar.audio.nextBusy
            enabled: bar.audio.canNext || busy
            onClicked: bar.audio.transport("next")
        }
    }
    Text {
        x: 12; y: 89
        text: "音量"
        color: Theme.panelTextDim
        font.pixelSize: 11
    }
    Slider {
        id: volume
        objectName: "trayAudioVolume"
        x: 48; y: 82
        width: Math.max(0, parent.width - 112)
        height: 28
        from: bar.audio.minimum
        to: bar.audio.maximum
        stepSize: bar.audio.step
        snapMode: Slider.SnapAlways
        value: typeof bar.audio.volume === "number" ? bar.audio.volume : from
        enabled: bar.audio.canVolume || bar.audio.volumeBusy
        Accessible.name: "音箱音量"
        property int gestureVersion: -1
        onPressedChanged: {
            if (pressed) gestureVersion = bar.audio.targetVersion
            else if (gestureVersion === bar.audio.targetVersion) bar.audio.set_volume(value)
        }
        // Keyboard steps commit as well; pointer drags commit only on release.
        onMoved: if (!pressed) bar.audio.set_volume(value)
        Keys.onPressed: function(event) {
            if (bar.audio.volumeBusy && [Qt.Key_Left, Qt.Key_Right, Qt.Key_Up,
                    Qt.Key_Down, Qt.Key_Home, Qt.Key_End, Qt.Key_PageUp,
                    Qt.Key_PageDown].includes(event.key)) event.accepted = true
        }
        MouseArea {
            anchors.fill: parent
            enabled: bar.audio.volumeBusy
            // Keep the pending keyboard gesture focused while blocking pointer
            // changes; the controller separately rejects duplicate commands.
            onWheel: function(wheel) { wheel.accepted = true }
        }
        background: Rectangle {
            x: volume.leftPadding
            y: volume.topPadding + (volume.availableHeight - height) / 2
            width: volume.availableWidth
            height: 5
            radius: 3
            color: Theme.panelBorder
            Rectangle {
                width: volume.visualPosition * parent.width
                height: parent.height
                radius: 3
                color: volume.enabled ? Theme.accent : Theme.panelTextDim
            }
        }
        handle: Rectangle {
            x: volume.leftPadding + volume.visualPosition * (volume.availableWidth - width)
            y: volume.topPadding + (volume.availableHeight - height) / 2
            width: 16; height: 16; radius: 8
            color: Theme.panelBg
            border.width: volume.activeFocus ? 4 : 3
            border.color: volume.enabled ? Theme.accent : Theme.panelTextDim
        }
    }
    Text {
        objectName: "trayAudioVolumeText"
        anchors.right: parent.right
        anchors.rightMargin: 12
        y: 89
        width: 48
        horizontalAlignment: Text.AlignRight
        text: volume.pressed ? Number(volume.value.toFixed(4)).toString() : bar.audio.volumeText
        color: Theme.panelText
        font.pixelSize: 12
        elide: Text.ElideRight
    }
    Text {
        objectName: "trayAudioStatus"
        x: 12; y: 116
        width: parent.width - 24
        height: 32
        text: bar.audio.error || (bar.audio.loading ? "正在读取音箱规格与状态…"
                                                  : "静音控制声音输出，不改变播放进度")
        color: Theme.panelTextDim
        font.pixelSize: 11
        wrapMode: Text.WordWrap
        maximumLineCount: 2
        elide: Text.ElideRight
        Accessible.name: text
    }
}
