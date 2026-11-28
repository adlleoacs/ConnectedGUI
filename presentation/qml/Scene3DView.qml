import QtQuick
import QtQuick3D

Item {
    id: root
    width: 800
    height: 600

    View3D {
        id: view3d
        anchors.fill: parent
        camera: bridge.cameraMode === "isometric" ? orthoCamera : perspCamera

        environment: SceneEnvironment {
            clearColor: "#0f172a"
            backgroundMode: SceneEnvironment.Color
            antialiasingMode: SceneEnvironment.MSAA
        }

        // Primary key light and soft fill light for crisp 3D depth shading.
        DirectionalLight {
            eulerRotation.x: -42
            eulerRotation.y: 35
            brightness: 1.15
            ambientColor: Qt.rgba(0.22, 0.27, 0.36, 1.0)
        }

        DirectionalLight {
            eulerRotation.x: -25
            eulerRotation.y: -135
            brightness: 0.45
        }

        // Camera pivot rig supporting orbit, pan, and dual projection cameras.
        Node {
            id: cameraRig
            position: Qt.vector3d(bridge.panX, bridge.panY, bridge.panZ)
            eulerRotation: Qt.vector3d(bridge.orbitPitch, bridge.orbitYaw, 0)

            PerspectiveCamera {
                id: perspCamera
                z: bridge.cameraDistance
                clipNear: 10
                clipFar: 10000
            }

            OrthographicCamera {
                id: orthoCamera
                z: 1100
                clipNear: 10
                clipFar: 10000
                horizontalMagnification: bridge.orthoZoom
                verticalMagnification: bridge.orthoZoom
            }
        }

        // Shared grid materials to avoid per-line material instantiation.
        PrincipledMaterial {
            id: gridAxisMaterial
            baseColor: "#334155"
            roughness: 0.9
        }

        PrincipledMaterial {
            id: gridLineMaterial
            baseColor: "#1e293b"
            roughness: 0.9
        }

        PrincipledMaterial {
            id: selectionHaloMaterial
            baseColor: "#f8fafc"
            emissiveFactor: Qt.vector3d(0.35, 0.75, 0.98)
            roughness: 0.2
        }

        // Subtle dark floor plane and reference grid lines.
        Node {
            id: gridContainer
            visible: bridge.gridVisible

            Model {
                source: "#Cube"
                position: Qt.vector3d(0, -10, 0)
                scale: Qt.vector3d(28, 0.04, 28)
                materials: PrincipledMaterial {
                    baseColor: "#111827"
                    roughness: 0.95
                }
            }

            Repeater3D {
                model: 17
                delegate: Node {
                    required property int index
                    readonly property real offset: (index - 8) * 150

                    Model {
                        source: "#Cube"
                        position: Qt.vector3d(offset, -7.5, 0)
                        scale: Qt.vector3d(0.018, 0.012, 24)
                        materials: offset === 0 ? gridAxisMaterial : gridLineMaterial
                    }

                    Model {
                        source: "#Cube"
                        position: Qt.vector3d(0, -7.5, offset)
                        scale: Qt.vector3d(24, 0.012, 0.018)
                        materials: offset === 0 ? gridAxisMaterial : gridLineMaterial
                    }
                }
            }
        }

        // Modular spatial group base platforms.
        Repeater3D {
            model: groupsModel
            delegate: Model {
                id: groupPlate
                required property string groupId
                required property real centerX
                required property real centerZ
                required property real plateWidth
                required property real plateDepth
                required property string colorHex
                required property bool isSelected
                property string groupIdRole: groupId

                source: "#Cube"
                position: Qt.vector3d(centerX, -3, centerZ)
                scale: Qt.vector3d(plateWidth / 100.0, 0.06, plateDepth / 100.0)
                pickable: true

                materials: PrincipledMaterial {
                    baseColor: groupPlate.isSelected ? "#38bdf8" : groupPlate.colorHex
                    emissiveFactor: groupPlate.isSelected
                        ? Qt.vector3d(0.18, 0.42, 0.62)
                        : Qt.vector3d(0.02, 0.04, 0.06)
                    roughness: 0.72
                }
            }
        }

        // Modular 3D objects mapped from application records.
        Repeater3D {
            model: objectsModel
            delegate: Model {
                id: objectMesh
                required property string objectId
                required property string geometryType
                required property real posX
                required property real posY
                required property real posZ
                required property real scaleX
                required property real scaleY
                required property real scaleZ
                required property string colorHex
                required property string visualState
                required property bool isSelected
                required property bool isGroupSelected
                property string objectIdRole: objectId

                position: Qt.vector3d(posX, posY, posZ)
                source: geometryType === "cylinder"
                    ? "#Cylinder"
                    : (geometryType === "sphere"
                        ? "#Sphere"
                        : (geometryType === "cone" ? "#Cone" : "#Cube"))
                scale: Qt.vector3d(scaleX, scaleY, scaleZ)
                pickable: true

                materials: PrincipledMaterial {
                    baseColor: objectMesh.colorHex
                    opacity: objectMesh.visualState === "muted" ? 0.45 : 1.0
                    roughness: 0.48
                    metalness: 0.12
                    emissiveFactor: objectMesh.isSelected
                        ? Qt.vector3d(0.38, 0.45, 0.55)
                        : (objectMesh.isGroupSelected
                            ? Qt.vector3d(0.16, 0.28, 0.42)
                            : (objectMesh.visualState === "highlighted"
                                ? Qt.vector3d(0.24, 0.24, 0.14)
                                : (objectMesh.visualState === "warning"
                                    ? Qt.vector3d(0.36, 0.12, 0.08)
                                    : Qt.vector3d(0, 0, 0))))
                }
            }
        }

        // Single shared selection halo disc tracking the selected object.
        Model {
            id: selectionHalo
            source: "#Cylinder"
            visible: bridge.hasSelectedObject
            position: Qt.vector3d(bridge.selectedHaloX, bridge.selectedHaloY, bridge.selectedHaloZ)
            scale: Qt.vector3d(0.7, 0.04, 0.7)
            materials: selectionHaloMaterial
        }
    }

    // Orbit, pan, and click-picking input overlay.
    MouseArea {
        id: interactionArea
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton

        property real lastX: 0
        property real lastY: 0
        property real pressX: 0
        property real pressY: 0
        property bool dragged: false
        property bool panning: false

        onPressed: function(mouse) {
            lastX = mouse.x
            lastY = mouse.y
            pressX = mouse.x
            pressY = mouse.y
            dragged = false
            panning = (mouse.button === Qt.RightButton)
                || (mouse.button === Qt.MiddleButton)
                || ((mouse.button === Qt.LeftButton) && ((mouse.modifiers & Qt.ShiftModifier) !== 0))
        }

        onPositionChanged: function(mouse) {
            var dx = mouse.x - lastX
            var dy = mouse.y - lastY
            lastX = mouse.x
            lastY = mouse.y

            if (!dragged) {
                var dist = Math.hypot(mouse.x - pressX, mouse.y - pressY)
                if (dist > 4) {
                    dragged = true
                }
            }

            if (!dragged) {
                return
            }

            if (panning) {
                var panScale = bridge.cameraMode === "isometric"
                    ? (1.1 / Math.max(0.15, bridge.orthoZoom))
                    : (bridge.cameraDistance / 680.0)
                bridge.pan(dx * panScale, dy * panScale)
            } else if ((mouse.buttons & Qt.LeftButton) !== 0) {
                bridge.orbit(-dx * 0.45, -dy * 0.35)
            }
        }

        onReleased: function(mouse) {
            if (!dragged && mouse.button === Qt.LeftButton) {
                var result = view3d.pick(mouse.x, mouse.y)
                if (result.objectHit) {
                    if (result.objectHit.objectIdRole !== undefined && result.objectHit.objectIdRole !== "") {
                        bridge.selectObject(result.objectHit.objectIdRole)
                        return
                    }
                    if (result.objectHit.groupIdRole !== undefined && result.objectHit.groupIdRole !== "") {
                        bridge.selectGroup(result.objectHit.groupIdRole)
                        return
                    }
                }
                bridge.clearSelection()
            }
        }
    }

    WheelHandler {
        onWheel: function(event) {
            if (event.angleDelta.y > 0) {
                bridge.zoom(0.88)
            } else if (event.angleDelta.y < 0) {
                bridge.zoom(1.14)
            }
        }
    }

    // Top-left technical HUD overlay.
    Rectangle {
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.margins: 12
        radius: 6
        color: "#cc0f172a"
        border.color: "#334155"
        border.width: 1
        implicitWidth: hudColumn.implicitWidth + 20
        implicitHeight: hudColumn.implicitHeight + 16

        Column {
            id: hudColumn
            anchors.centerIn: parent
            spacing: 3

            Text {
                color: "#f8fafc"
                font.pixelSize: 12
                font.bold: true
                text: "Projection: " + (bridge.cameraMode === "isometric" ? "Isometric" : "Perspective")
                    + "  |  Objects: " + bridge.objectCount
                    + "  |  Groups: " + bridge.groupCount
            }

            Text {
                color: "#cbd5e1"
                font.pixelSize: 11
                text: "Yaw: " + bridge.orbitYaw.toFixed(1) + "°"
                    + "  Pitch: " + bridge.orbitPitch.toFixed(1) + "°"
                    + "  Zoom: " + (bridge.cameraMode === "isometric"
                        ? (bridge.orthoZoom.toFixed(2) + "x")
                        : bridge.cameraDistance.toFixed(0))
            }

            Text {
                color: "#94a3b8"
                font.pixelSize: 10
                text: "L-Drag: Orbit  |  R/Shift-Drag: Pan  |  Wheel: Zoom  |  Click: Select"
            }
        }
    }

    // Loading overlay blocking pointer/wheel interaction while refreshing.
    Rectangle {
        anchors.fill: parent
        visible: bridge.isLoading
        color: "#880f172a"

        MouseArea {
            anchors.fill: parent
            enabled: bridge.isLoading
            acceptedButtons: Qt.AllButtons
            hoverEnabled: true
        }

        WheelHandler {
            enabled: bridge.isLoading
        }

        Rectangle {
            anchors.centerIn: parent
            radius: 8
            color: "#1e293b"
            border.color: "#38bdf8"
            border.width: 1
            implicitWidth: loadingText.implicitWidth + 32
            implicitHeight: loadingText.implicitHeight + 20

            Text {
                id: loadingText
                anchors.centerIn: parent
                color: "#f8fafc"
                font.pixelSize: 13
                font.bold: true
                text: "Building 3D Scene..."
            }
        }
    }
}
