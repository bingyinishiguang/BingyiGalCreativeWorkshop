import QtQuick
import QtQuick.Controls

ToolTip {
    id: control

    //2026-11-30 冰翼风提示气泡：替换Basic样式的白底圆角+阴影浮层，
    //与取用精灵暗色界面同一套色板（elevated底+冰蓝描边，无阴影）。
    delay: 500

    topPadding: 6
    bottomPadding: 6
    leftPadding: 10
    rightPadding: 10

    contentItem: Text {
        text: control.text
        font: control.font
        color: "#f9feff"
        wrapMode: Text.Wrap
    }

    background: Rectangle {
        radius: 6
        color: "#0e1c30"
        border.width: 1
        border.color: "#3869b8ef"
    }
}
