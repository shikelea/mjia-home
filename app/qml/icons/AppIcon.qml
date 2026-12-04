import QtQuick
import QtQuick.Shapes
import "AntDesignPaths.js" as AntDesign

// One native vector shape: no emoji/font fallback, image downloads or color effects.
Item {
    id: icon
    property string name: ""
    property color color: "#ffffff"
    implicitWidth: 20
    implicitHeight: 20
    readonly property real extent: Math.max(0, Math.min(width, height))
    Accessible.ignored: true

    Shape {
        x: (icon.width - icon.extent) / 2
        y: (icon.height - icon.extent) / 2
        width: 1024
        height: 1024
        transform: Scale { xScale: icon.extent / 1024; yScale: xScale }
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            fillColor: icon.color
            strokeColor: "transparent"
            strokeWidth: 0
            PathSvg { path: AntDesign.path(icon.name) }
        }
    }
}
