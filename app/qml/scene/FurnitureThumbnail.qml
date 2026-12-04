import QtQuick
import QtQuick3D
import "../prototype" as Prototype

View3D {
    id: preview

    property string furnitureType: "sofa"
    property real furnitureWidth: 1.0
    property real furnitureDepth: 1.0
    property real furnitureHeight: 0.5
    property color furnitureColor: "#abb7ca"

    readonly property real extent: Math.max(furnitureWidth, furnitureDepth,
                                               furnitureHeight, 0.5) * 100
    readonly property var assetTypes: ["stove", "fridge", "washing_machine", "toilet"]

    environment: SceneEnvironment {
        backgroundMode: SceneEnvironment.Transparent
        tonemapMode: SceneEnvironment.TonemapModeLinear
        antialiasingMode: SceneEnvironment.MSAA
        antialiasingQuality: SceneEnvironment.High
    }

    importScene: Node {
        PerspectiveCamera {
            position: Qt.vector3d(preview.extent * 1.6, preview.extent * 1.75,
                                 preview.extent * 1.85)
            eulerRotation: Qt.vector3d(-35, 41, 0)
            fieldOfView: 25
            clipNear: 1
            clipFar: preview.extent * 30
        }

        DirectionalLight {
            eulerRotation: Qt.vector3d(-40, -35, 0)
            brightness: 1.05
            ambientColor: "#9da9bd"
            color: "#fffdf9"
        }

        DirectionalLight {
            eulerRotation: Qt.vector3d(-25, 145, 0)
            brightness: 0.42
            color: "#c7d5ed"
        }

        Prototype.AssetFurniture {
            type: preview.furnitureType
            w: preview.furnitureWidth
            d: preview.furnitureDepth
            h: preview.furnitureHeight
            color: preview.furnitureColor
            preferAsset: preview.assetTypes.indexOf(preview.furnitureType) >= 0
        }
    }
}
