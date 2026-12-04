import QtQuick
import QtQuick3D
import QtQuick3D.AssetUtils

Node {
    id: root

    property string type: "box"
    property real w: 1.0
    property real d: 1.0
    property real h: 0.5
    property color color: "#929bb1"
    // The sample plan can choose the rounded procedural presentation for
    // upholstery and casework while keeping catalog models for appliances.
    property bool preferAsset: true

    readonly property var spec: typeof SceneAssets !== "undefined"
                                 ? SceneAssets.assetFor(type) : ({})
    readonly property bool hasSource: !!spec.source
    readonly property vector3d sourceMinimum: spec.minimum || Qt.vector3d(0, 0, 0)
    readonly property vector3d sourceMaximum: spec.maximum || Qt.vector3d(0, 0, 0)
    readonly property real extentX: sourceMaximum.x - sourceMinimum.x
    readonly property real extentY: sourceMaximum.y - sourceMinimum.y
    readonly property real extentZ: sourceMaximum.z - sourceMinimum.z
    readonly property bool validBounds: extentX > 0.00001
                                        && extentY > 0.00001
                                        && extentZ > 0.00001
                                        && isFinite(extentX)
                                        && isFinite(extentY)
                                        && isFinite(extentZ)
    readonly property real assetYaw: spec.yawOffset || 0
    readonly property real orientedExtentX: Math.abs(Math.cos(assetYaw * Math.PI / 180)) * extentX
                                            + Math.abs(Math.sin(assetYaw * Math.PI / 180)) * extentZ
    readonly property real orientedExtentZ: Math.abs(Math.sin(assetYaw * Math.PI / 180)) * extentX
                                            + Math.abs(Math.cos(assetYaw * Math.PI / 180)) * extentZ
    readonly property vector3d fitScale: Qt.vector3d(
        validBounds ? w * 100 / orientedExtentX : 1,
        validBounds ? h * 100 / extentY : 1,
        validBounds ? d * 100 / orientedExtentZ : 1)
    readonly property bool usingAsset: preferAsset && hasSource
                                       && imported.status === RuntimeLoader.Success
                                       && validBounds
    readonly property bool showingFallback: fallback.active
    readonly property string assetError: imported.status === RuntimeLoader.Error
                                         ? imported.errorString : ""

    Node {
        scale: root.fitScale
        visible: root.usingAsset
        Node {
            eulerRotation.y: root.assetYaw
            RuntimeLoader {
                id: imported
                source: root.preferAsset && root.hasSource && root.validBounds
                        ? root.spec.source : ""
                position: Qt.vector3d(
                    -(root.sourceMinimum.x + root.extentX / 2),
                    -root.sourceMinimum.y,
                    -(root.sourceMinimum.z + root.extentZ / 2))
            }
        }
    }

    Loader3D {
        id: fallback
        active: !root.usingAsset
        sourceComponent: Furniture {
            type: root.type
            w: root.w
            d: root.d
            h: root.h
            color: root.color
        }
    }
}
