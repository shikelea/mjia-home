import QtQuick
import QtQuick3D
import MiHome.Scene 1.0

// Furniture dimensions and all component offsets are metres. The shared metric
// model converts offsets to the scene's centimetres; geometry does the same for
// its vertices. Origin: bounding-box centre at ground level. Front: +Z.
Node {
    id: furni

    property string type: "box"
    property real w: 1.0
    property real d: 1.0
    property real h: 0.5
    property color color: "#929bb1"

    readonly property color cMain: color
    readonly property color cDark: Qt.darker(color, 1.14)
    readonly property color cLight: Qt.lighter(color, 1.09)
    readonly property color cTrim: Qt.darker(color, 1.06)
    readonly property color cInset: Qt.darker(color, 1.48)
    readonly property var knownTypes: [
        "sofa", "bed", "nightstand", "wardrobe", "cabinet", "desk",
        "dining_table", "chair", "office_chair", "coffee_table", "tv_stand",
        "kitchen_counter", "stove", "fridge", "washing_machine", "toilet"
    ]

    function m(value) { return value * 100; }

    // Only this base component converts local positions. Every furniture part
    // uses px/py/pz in metres, including the built-in cylinder/sphere meshes.
    component MetricModel: Model {
        id: metricPart
        property real px: 0
        property real py: 0
        property real pz: 0
        property color col: furni.cMain
        position: Qt.vector3d(furni.m(px), furni.m(py), furni.m(pz))
        castsShadows: true
        receivesShadows: true
        materials: PrincipledMaterial {
            baseColor: metricPart.col
            roughness: 0.92
            metalness: 0
            specularAmount: 0.2
        }
    }

    component RoundedPart: MetricModel {
        id: roundedPart
        property real pw: 0.1
        property real ph: 0.1
        property real pd: 0.1
        property real radius: 0.03
        // One write builds the mesh once; four separate dimension
        // properties rebuilt it after each of them.
        geometry: RoundedBoxGeometry {
            dimensions: Qt.vector4d(roundedPart.pw, roundedPart.ph,
                                    roundedPart.pd, roundedPart.radius)
        }
    }

    // Qt's built-in meshes are 100 cm across, so their scales are metres.
    component Rod: MetricModel {
        property real diameter: 0.05
        property real length: 0.5
        source: "#Cylinder"
        scale: Qt.vector3d(diameter, length, diameter)
    }

    component Ellipsoid: MetricModel {
        property real pw: 0.1
        property real ph: 0.1
        property real pd: 0.1
        source: "#Sphere"
        scale: Qt.vector3d(pw, ph, pd)
    }

    component FourLegs: Node {
        id: legs
        property real width: furni.w
        property real depth: furni.d
        property real height: 0.6
        property real thickness: 0.045
        property real inset: 0.07
        property color col: furni.cDark
        Repeater3D {
            model: 4
            delegate: RoundedPart {
                required property int index
                px: (index % 2 === 0 ? -1 : 1) * (legs.width / 2 - legs.inset)
                py: legs.height / 2
                pz: (index < 2 ? -1 : 1) * (legs.depth / 2 - legs.inset)
                pw: legs.thickness
                ph: legs.height
                pd: legs.thickness
                radius: legs.thickness * 0.23
                col: legs.col
            }
        }
    }

    Loader3D {
        active: furni.type === "sofa"
        sourceComponent: Node {
            id: sofa
            readonly property real arm: Math.min(0.17, furni.w * 0.09)
            readonly property real back: Math.min(0.14, furni.d * 0.17)
            readonly property real cushion: (furni.w - arm * 2 - 0.055) / 3
            FourLegs {
                height: 0.08; thickness: 0.07; inset: 0.15
            }
            RoundedPart {
                py: 0.08 + furni.h * 0.125
                pw: furni.w - 0.03; ph: furni.h * 0.25; pd: furni.d - 0.02
                radius: 0.045; col: furni.cDark
            }
            RoundedPart {
                py: furni.h * 0.59; pz: -furni.d / 2 + sofa.back / 2
                pw: furni.w - 0.03; ph: furni.h * 0.50; pd: sofa.back
                radius: 0.045
            }
            Repeater3D {
                model: 3
                delegate: Node {
                    required property int index
                    readonly property real cx: (index - 1) * sofa.cushion
                    RoundedPart {
                        px: parent.cx; py: 0.08 + furni.h * 0.325
                        pz: sofa.back / 2 - 0.02
                        pw: sofa.cushion - 0.018; ph: furni.h * 0.15
                        pd: furni.d - sofa.back - 0.065
                        radius: 0.045; col: furni.cLight
                    }
                    RoundedPart {
                        px: parent.cx; py: furni.h * 0.72
                        pz: -furni.d / 2 + sofa.back * 0.87
                        pw: sofa.cushion - 0.018; ph: furni.h * 0.39; pd: 0.115
                        radius: 0.045; col: furni.cLight
                        eulerRotation.x: -5
                    }
                }
            }
            Repeater3D {
                model: 2
                delegate: RoundedPart {
                    required property int index
                    px: (index === 0 ? -1 : 1) * (furni.w - sofa.arm) / 2
                    py: 0.08 + furni.h * 0.32
                    pw: sofa.arm; ph: furni.h * 0.64; pd: furni.d
                    radius: 0.045
                }
            }
        }
    }

    Loader3D {
        active: furni.type === "bed"
        sourceComponent: Node {
            id: bed
            readonly property real frameH: furni.h * 0.26
            readonly property real mattressH: furni.h * 0.22
            readonly property real mattressTop: frameH + mattressH + 0.045
            readonly property real pillowW: (furni.w - 0.24) / 2
            RoundedPart {
                py: 0.035 + bed.frameH / 2
                pw: furni.w; ph: bed.frameH; pd: furni.d
                radius: 0.045; col: furni.cDark
            }
            RoundedPart {
                py: bed.frameH + 0.045 + bed.mattressH / 2; pz: 0.035
                pw: furni.w - 0.065; ph: bed.mattressH; pd: furni.d - 0.13
                radius: 0.065; col: furni.cLight
            }
            RoundedPart {
                py: furni.h / 2; pz: -furni.d / 2 + 0.07
                pw: furni.w; ph: furni.h; pd: 0.14
                radius: 0.035
            }
            RoundedPart {
                py: furni.h * 0.73; pz: -furni.d / 2 + 0.151
                pw: furni.w - 0.12; ph: furni.h * 0.35; pd: 0.055
                radius: 0.025; col: furni.cLight
            }
            Repeater3D {
                model: 2
                delegate: RoundedPart {
                    required property int index
                    px: (index === 0 ? -1 : 1) * (bed.pillowW / 2 + 0.028)
                    py: bed.mattressTop + 0.055; pz: -furni.d / 2 + 0.43
                    pw: bed.pillowW; ph: 0.115; pd: 0.39
                    radius: 0.075; col: furni.cLight
                    eulerRotation.x: 7
                }
            }
            // Three broad bands give the blanket a folded, upholstered edge.
            Repeater3D {
                model: 3
                delegate: RoundedPart {
                    required property int index
                    readonly property real bandDepth: (furni.d - 0.76) / 3
                    py: bed.mattressTop + 0.031
                    pz: -furni.d / 2 + 0.73 + bandDepth * (index + 0.5)
                    pw: furni.w - 0.09; ph: 0.075; pd: bandDepth - 0.012
                    radius: 0.028
                    col: index === 0 ? furni.cMain : furni.cTrim
                }
            }
            RoundedPart {
                py: bed.mattressTop + 0.072; pz: -furni.d / 2 + 0.78
                pw: furni.w - 0.10; ph: 0.035; pd: 0.15
                radius: 0.018; col: furni.cMain
            }
        }
    }

    Loader3D {
        active: furni.type === "nightstand"
        sourceComponent: Node {
            RoundedPart {
                py: (furni.h - 0.045) / 2
                pw: furni.w; ph: furni.h - 0.045; pd: furni.d
                radius: 0.022
            }
            RoundedPart {
                py: furni.h - 0.025
                pw: furni.w + 0.015; ph: 0.05; pd: furni.d + 0.015
                radius: 0.018; col: furni.cLight
            }
            Repeater3D {
                model: 2
                delegate: RoundedPart {
                    required property int index
                    py: furni.h * (0.28 + index * 0.43); pz: furni.d / 2 + 0.007
                    pw: furni.w - 0.045; ph: furni.h * 0.39; pd: 0.025
                    radius: 0.009; col: index === 0 ? furni.cTrim : furni.cMain
                }
            }
        }
    }

    Loader3D {
        active: furni.type === "wardrobe" || furni.type === "cabinet"
        sourceComponent: Node {
            id: wardrobe
            readonly property int doors: furni.w >= 1.6 ? 3 : 2
            readonly property real doorW: (furni.w - 0.055) / doors
            RoundedPart {
                py: furni.h / 2
                pw: furni.w; ph: furni.h; pd: furni.d
                radius: 0.016; col: furni.cDark
            }
            Repeater3D {
                model: wardrobe.doors
                delegate: RoundedPart {
                    required property int index
                    px: -furni.w / 2 + 0.0275 + wardrobe.doorW * (index + 0.5)
                    py: furni.h / 2 + 0.015; pz: furni.d / 2 + 0.005
                    pw: wardrobe.doorW - 0.012; ph: furni.h - 0.045; pd: 0.035
                    radius: 0.009
                    col: index % 2 === 0 ? furni.cMain : furni.cLight
                }
            }
            RoundedPart {
                py: 0.032; pz: 0.008
                pw: furni.w - 0.045; ph: 0.065; pd: furni.d - 0.03
                radius: 0.006; col: furni.cDark
            }
        }
    }

    Loader3D {
        active: furni.type === "desk"
        sourceComponent: Node {
            id: desk
            readonly property real top: 0.065
            readonly property real pedestal: Math.min(0.34, furni.w * 0.24)
            RoundedPart {
                py: furni.h - desk.top / 2
                pw: furni.w; ph: desk.top; pd: furni.d
                radius: 0.045; col: furni.cLight
            }
            RoundedPart {
                px: -furni.w / 2 + desk.pedestal / 2 + 0.04
                py: (furni.h - desk.top) / 2
                pw: desk.pedestal; ph: furni.h - desk.top; pd: furni.d - 0.08
                radius: 0.018
            }
            RoundedPart {
                px: furni.w / 2 - 0.07; py: (furni.h - desk.top) / 2
                pw: 0.065; ph: furni.h - desk.top; pd: furni.d - 0.10
                radius: 0.013; col: furni.cTrim
            }
            Repeater3D {
                model: 2
                delegate: RoundedPart {
                    required property int index
                    px: -furni.w / 2 + desk.pedestal / 2 + 0.04
                    py: furni.h * (0.32 + index * 0.32); pz: furni.d / 2 - 0.032
                    pw: desk.pedestal - 0.05; ph: 0.012; pd: 0.008
                    radius: 0.003; col: furni.cDark
                }
            }
        }
    }

    Loader3D {
        active: furni.type === "dining_table"
        sourceComponent: Node {
            RoundedPart {
                py: furni.h - 0.04
                pw: furni.w; ph: 0.08; pd: furni.d
                radius: Math.min(furni.d * 0.27, 0.20); col: furni.cLight
            }
            FourLegs {
                height: furni.h - 0.08; thickness: 0.055; inset: 0.13
            }
        }
    }

    Loader3D {
        active: furni.type === "chair"
        sourceComponent: Node {
            id: chair
            readonly property real seatY: furni.h * 0.52
            readonly property real seatH: 0.065
            FourLegs {
                height: chair.seatY - chair.seatH / 2
                thickness: 0.035; inset: 0.045
            }
            RoundedPart {
                py: chair.seatY
                pw: furni.w; ph: chair.seatH; pd: furni.d
                radius: 0.065; col: furni.cLight
            }
            RoundedPart {
                py: (furni.h + chair.seatY) / 2
                pz: -furni.d / 2 + 0.025
                pw: furni.w - 0.015; ph: furni.h - chair.seatY; pd: 0.075
                radius: 0.065
                eulerRotation.x: -4
            }
        }
    }

    Loader3D {
        active: furni.type === "office_chair"
        sourceComponent: Node {
            id: office
            readonly property real seatY: furni.h * 0.48
            readonly property real baseRadius: Math.min(furni.w, furni.d) * 0.43
            Rod {
                py: office.seatY / 2
                diameter: 0.055; length: office.seatY - 0.03
                col: furni.cDark
            }
            Repeater3D {
                model: 5
                delegate: Node {
                    required property int index
                    eulerRotation.y: index * 72
                    RoundedPart {
                        px: office.baseRadius / 2; py: 0.05
                        pw: office.baseRadius; ph: 0.035; pd: 0.035
                        radius: 0.014; col: furni.cDark
                    }
                    Ellipsoid {
                        px: office.baseRadius; py: 0.026
                        pw: 0.055; ph: 0.05; pd: 0.055
                        col: furni.cDark
                    }
                }
            }
            RoundedPart {
                py: office.seatY
                pw: furni.w; ph: 0.085; pd: furni.d
                radius: 0.09; col: furni.cLight
            }
            RoundedPart {
                py: (furni.h + office.seatY) / 2
                pz: -furni.d / 2 + 0.025
                pw: furni.w - 0.045; ph: furni.h - office.seatY; pd: 0.075
                radius: 0.08
                eulerRotation.x: -6
            }
        }
    }

    Loader3D {
        active: furni.type === "coffee_table"
        sourceComponent: Node {
            // Axis-clamped corner radii keep the top capsule-shaped even when
            // its thickness is much smaller than its plan-view corner radius.
            RoundedPart {
                py: furni.h - 0.045
                pw: furni.w; ph: 0.09; pd: furni.d
                radius: Math.min(furni.w, furni.d) / 2; col: furni.cLight
            }
            RoundedPart {
                py: (furni.h - 0.08) / 2
                pw: furni.w - 0.14; ph: furni.h - 0.08; pd: furni.d - 0.14
                radius: Math.min(furni.w - 0.14, furni.d - 0.14) / 2
                col: furni.cTrim
            }
        }
    }

    Loader3D {
        active: furni.type === "tv_stand" || furni.type === "kitchen_counter"
        sourceComponent: Node {
            id: counter
            readonly property int panels: Math.max(2, Math.round(furni.w / 0.60))
            readonly property real panelW: (furni.w - 0.04) / panels
            RoundedPart {
                py: furni.h / 2
                pw: furni.w; ph: furni.h; pd: furni.d
                radius: 0.018; col: furni.cDark
            }
            RoundedPart {
                py: furni.h - 0.018
                pw: furni.w + 0.015; ph: 0.045; pd: furni.d + 0.015
                radius: 0.016; col: furni.cLight
            }
            Repeater3D {
                model: counter.panels
                delegate: RoundedPart {
                    required property int index
                    px: -furni.w / 2 + 0.02 + counter.panelW * (index + 0.5)
                    py: furni.h * 0.48; pz: furni.d / 2 + 0.008
                    pw: counter.panelW - 0.012; ph: furni.h - 0.075; pd: 0.025
                    radius: 0.007
                    col: index % 2 === 0 ? furni.cMain : furni.cTrim
                }
            }
        }
    }

    Loader3D {
        active: furni.type === "stove"
        sourceComponent: Node {
            id: stove
            readonly property real burnerR: Math.min(furni.w * 0.15, furni.d * 0.19)
            RoundedPart {
                py: furni.h / 2
                pw: furni.w; ph: furni.h; pd: furni.d
                radius: 0.019
            }
            RoundedPart {
                py: furni.h + 0.012
                pw: furni.w + 0.012; ph: 0.035; pd: furni.d + 0.012
                radius: 0.018; col: furni.cTrim
            }
            Repeater3D {
                model: 2
                delegate: Node {
                    required property int index
                    x: furni.m((index === 0 ? -1 : 1) * furni.w * 0.24)
                    Rod {
                        py: furni.h + 0.04
                        diameter: stove.burnerR * 2; length: 0.022
                        col: furni.cDark
                    }
                    Rod {
                        py: furni.h + 0.054
                        diameter: stove.burnerR * 1.18; length: 0.016
                        col: furni.cMain
                    }
                    Rod {
                        py: furni.h + 0.065
                        diameter: stove.burnerR * 0.57; length: 0.015
                        col: furni.cInset
                    }
                    Repeater3D {
                        model: 4
                        delegate: RoundedPart {
                            required property int index
                            readonly property real angle: index * Math.PI / 2
                            px: Math.cos(angle) * stove.burnerR * 0.75
                            py: furni.h + 0.069
                            pz: Math.sin(angle) * stove.burnerR * 0.75
                            pw: stove.burnerR * 0.67; ph: 0.018; pd: 0.022
                            radius: 0.005; col: furni.cDark
                            eulerRotation.y: -index * 90
                        }
                    }
                }
            }
            Repeater3D {
                model: 2
                delegate: Rod {
                    required property int index
                    px: (index === 0 ? -1 : 1) * furni.w * 0.13
                    py: furni.h * 0.83; pz: furni.d / 2 + 0.025
                    diameter: 0.045; length: 0.035
                    eulerRotation.x: 90; col: furni.cDark
                }
            }
        }
    }

    Loader3D {
        active: furni.type === "fridge"
        sourceComponent: Node {
            RoundedPart {
                py: furni.h / 2
                pw: furni.w; ph: furni.h; pd: furni.d
                radius: 0.035; col: furni.cDark
            }
            RoundedPart {
                py: furni.h * 0.31; pz: furni.d / 2 - 0.005
                pw: furni.w - 0.02; ph: furni.h * 0.61; pd: 0.055
                radius: 0.022; col: furni.cLight
            }
            RoundedPart {
                py: furni.h * 0.811; pz: furni.d / 2 - 0.005
                pw: furni.w - 0.02; ph: furni.h * 0.365; pd: 0.055
                radius: 0.022; col: furni.cLight
            }
            RoundedPart {
                px: furni.w * 0.34; py: furni.h * 0.52; pz: furni.d / 2 + 0.031
                pw: 0.022; ph: furni.h * 0.16; pd: 0.025
                radius: 0.01; col: furni.cTrim
            }
        }
    }

    Loader3D {
        active: furni.type === "washing_machine"
        sourceComponent: Node {
            id: washer
            readonly property real rim: Math.min(furni.w, furni.d) * 0.13
            readonly property real top: furni.h - 0.045
            RoundedPart {
                py: (furni.h - 0.11) / 2
                pw: furni.w; ph: furni.h - 0.11; pd: furni.d
                radius: 0.025
            }
            // The opening sits below four separate rim pieces, so it reads as
            // a recessed top-loading tub from the elevated scene camera.
            RoundedPart {
                py: furni.h - 0.12; pz: 0.015
                pw: furni.w - washer.rim; ph: 0.035; pd: furni.d - washer.rim
                radius: 0.08; col: furni.cInset
            }
            Repeater3D {
                model: 2
                delegate: RoundedPart {
                    required property int index
                    px: (index === 0 ? -1 : 1) * (furni.w - washer.rim) / 2
                    py: washer.top
                    pw: washer.rim; ph: 0.09; pd: furni.d
                    radius: 0.018; col: furni.cLight
                }
            }
            Repeater3D {
                model: 2
                delegate: RoundedPart {
                    required property int index
                    py: washer.top
                    pz: (index === 0 ? -1 : 1) * (furni.d - washer.rim) / 2
                    pw: furni.w - washer.rim * 1.2; ph: 0.09; pd: washer.rim
                    radius: 0.018; col: furni.cLight
                }
            }
            RoundedPart {
                py: furni.h + 0.015; pz: -furni.d / 2 + washer.rim * 0.53
                pw: furni.w - 0.04; ph: 0.05; pd: washer.rim * 0.8
                radius: 0.013; col: furni.cTrim
            }
            RoundedPart {
                px: furni.w * 0.22; py: furni.h + 0.044
                pz: -furni.d / 2 + washer.rim * 0.53
                pw: furni.w * 0.18; ph: 0.008; pd: washer.rim * 0.37
                radius: 0.004; col: furni.cInset
            }
            RoundedPart {
                py: furni.h * 0.42; pz: furni.d / 2 + 0.005
                pw: furni.w - 0.055; ph: furni.h * 0.69; pd: 0.018
                radius: 0.013
            }
        }
    }

    Loader3D {
        active: furni.type === "toilet"
        sourceComponent: Node {
            RoundedPart {
                py: furni.h * 0.20; pz: furni.d * 0.08
                pw: furni.w * 0.56; ph: furni.h * 0.40; pd: furni.d * 0.49
                radius: furni.w * 0.15; col: furni.cTrim
            }
            Ellipsoid {
                py: furni.h * 0.43; pz: furni.d * 0.12
                pw: furni.w; ph: furni.h * 0.39; pd: furni.d * 0.73
                col: furni.cLight
            }
            Ellipsoid {
                py: furni.h * 0.604; pz: furni.d * 0.14
                pw: furni.w * 0.92; ph: 0.055; pd: furni.d * 0.65
                col: furni.cMain
            }
            Ellipsoid {
                py: furni.h * 0.636; pz: furni.d * 0.15
                pw: furni.w * 0.60; ph: 0.011; pd: furni.d * 0.40
                col: furni.cDark
            }
            RoundedPart {
                py: furni.h * 0.65; pz: -furni.d * 0.34
                pw: furni.w * 0.83; ph: furni.h * 0.70; pd: furni.d * 0.25
                radius: 0.045; col: furni.cLight
            }
            RoundedPart {
                py: furni.h - 0.01; pz: -furni.d * 0.34
                pw: furni.w * 0.86; ph: 0.035; pd: furni.d * 0.27
                radius: 0.026; col: furni.cMain
            }
        }
    }

    Loader3D {
        active: !furni.knownTypes.includes(furni.type)
        sourceComponent: RoundedPart {
            py: furni.h / 2
            pw: furni.w; ph: furni.h; pd: furni.d
        }
    }
}
