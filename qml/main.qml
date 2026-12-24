// Doom for Sensus - the controls. The picture itself is not here: the program draws it over the "game" rectangle
// (src/screen.c). The program sets the properties below from what the unit tells it (src/shell.cpp).
//
// All touches come to one place, and after each change the set of keys that are held is worked out anew from all
// fingers that are down. So no key can stay stuck, and a thumb may slide from one button to the next.
import QtQuick 2.0

Item {
    id: plane
    width: 768; height: 1024

    property int safeX: 0
    property int safeY: 0
    property int safeWidth: 0
    property int safeHeight: 0
    property int gameX: 0
    property int gameY: 0
    property int gameWidth: 0
    property int gameHeight: 0
    property int layoutState: 0                   // 3: a place on the home screen, 4: full screen
    property string problem: ""
    property bool full: layoutState === 4

    signal fullScreenAsked()
    signal gameKey(int code, int down)

    // engine/doomkeys.h
    property int kUp: 0xad
    property int kDown: 0xaf
    property int kLeft: 0xac
    property int kRight: 0xae
    property int kStrafeLeft: 0xa0
    property int kStrafeRight: 0xa1
    property int kUse: 0xa2
    property int kFire: 0xa3
    property int kRun: 0xb6
    property int kMenu: 27
    property int kMap: 9
    property int kWeapon: 0x5d

    property var held: ({})                       // the keys that are down now
    property bool running: false

    onFullChanged: refresh(null)

    function inside(item, x, y) {
        var p = item.mapFromItem(plane, x, y);
        return p.x >= 0 && p.y >= 0 && p.x < item.width && p.y < item.height;
    }

    function keysAt(p, want) {
        var dx = p.startX - stick.centreX, dy = p.startY - stick.centreY, reach = stick.width / 2 + 16;
        if (dx * dx + dy * dy < reach * reach) {  // began on the stick: it stays the stick's, wherever it goes
            dx = p.x - stick.centreX; dy = p.y - stick.centreY;
            var far = Math.sqrt(dx * dx + dy * dy), dead = stick.width * 0.13;
            if (far > dead) {
                if (dy < -0.38 * far) want[kUp] = true;
                if (dy > 0.38 * far) want[kDown] = true;
                if (dx < -0.38 * far) want[kLeft] = true;
                if (dx > 0.38 * far) want[kRight] = true;
            }
            var most = stick.width * 0.32, by = far > most ? most / far : 1;
            stick.knobX = dx * by; stick.knobY = dy * by;
            return true;
        }
        for (var i = 0; i < buttons.children.length; i++) {
            var b = buttons.children[i];
            if (b.code !== undefined && inside(b, p.x, p.y)) { want[b.code] = true; return false; }
        }
        if (inside(game, p.x, p.y)) want[kFire] = true;
        return false;
    }

    // gone: the fingers just lifted, which some versions of Qt still call pressed at that moment
    function refresh(gone) {
        var want = {}, onStick = false, k, i, j;
        var all = [t0, t1, t2, t3, t4, single];
        if (full && problem === "") {
            for (i = 0; i < all.length; i++) {
                var lifted = !all[i].pressed;
                for (j = 0; gone && j < gone.length; j++) if (gone[j] === all[i]) lifted = true;
                if (!lifted && keysAt(all[i], want)) onStick = true;
            }
        }
        if (!onStick) { stick.knobX = 0; stick.knobY = 0; }
        if (want[kRun] && !held[kRun]) { running = !running; gameKey(kRun, running ? 1 : 0); }
        for (k in held) if (!want[k] && +k !== kRun) gameKey(+k, 0);
        for (k in want) if (!held[k] && +k !== kRun) gameKey(+k, 1);
        held = want;
    }

    Rectangle {                                   // everything outside of the app's place stays see-through
        x: plane.safeX; y: plane.safeY; width: plane.safeWidth; height: plane.safeHeight
        color: "#0e0b0a"
    }
    Rectangle {
        id: game
        x: plane.gameX; y: plane.gameY; width: plane.gameWidth; height: plane.gameHeight
        color: "black"
        Text {
            anchors.centerIn: parent
            width: parent.width - 60
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            text: plane.problem === "" ? "Loading Doom" : "Doom has stopped.\n\n" + plane.problem
            color: "#d8c8b8"; font.pixelSize: 28
        }
    }

    // ---- full screen: the controls ----
    Item {
        id: controls
        visible: plane.full
        x: plane.safeX; y: plane.gameY + plane.gameHeight
        width: plane.safeWidth; height: plane.safeY + plane.safeHeight - y

        Rectangle {
            id: stick
            property real centreX: controls.x + x + width / 2
            property real centreY: controls.y + y + height / 2
            property real knobX: 0
            property real knobY: 0
            width: Math.min(256, controls.height - 24); height: width; radius: width / 2
            x: 14; anchors.verticalCenter: parent.verticalCenter
            color: "#1d1715"; border.color: "#4a3a32"; border.width: 3
            Rectangle {
                width: parent.width * 0.4; height: width; radius: width / 2
                x: (parent.width - width) / 2 + stick.knobX; y: (parent.height - height) / 2 + stick.knobY
                color: "#6b5346"; border.color: "#94786a"; border.width: 3
            }
        }

        Item {
            id: buttons
            anchors.fill: parent
            property real colLeft: stick.x + stick.width + 18
            property real colRightWidth: 200
            property real colRight: width - colRightWidth - 14
            property real colMiddle: colRight - colLeft - 18
            property real rowTop: stick.y
            property real rowHeight: (stick.height - 24) / 3
            Key { code: plane.kMenu; label: "MENU"; x: buttons.colLeft; y: buttons.rowTop; width: (buttons.colMiddle - 12) / 2; height: buttons.rowHeight }
            Key { code: plane.kMap; label: "MAP"; x: buttons.colLeft + (buttons.colMiddle + 12) / 2; y: buttons.rowTop; width: (buttons.colMiddle - 12) / 2; height: buttons.rowHeight }
            Key { code: plane.kWeapon; label: "WEAPON"; x: buttons.colLeft; y: buttons.rowTop + buttons.rowHeight + 12; width: (buttons.colMiddle - 12) / 2; height: buttons.rowHeight }
            Key { code: plane.kRun; label: "RUN"; lit: plane.running; x: buttons.colLeft + (buttons.colMiddle + 12) / 2; y: buttons.rowTop + buttons.rowHeight + 12; width: (buttons.colMiddle - 12) / 2; height: buttons.rowHeight }
            Key { code: plane.kStrafeLeft; label: "< STEP"; x: buttons.colLeft; y: buttons.rowTop + 2 * buttons.rowHeight + 24; width: (buttons.colMiddle - 12) / 2; height: buttons.rowHeight }
            Key { code: plane.kStrafeRight; label: "STEP >"; x: buttons.colLeft + (buttons.colMiddle + 12) / 2; y: buttons.rowTop + 2 * buttons.rowHeight + 24; width: (buttons.colMiddle - 12) / 2; height: buttons.rowHeight }
            Key { code: plane.kUse; label: "USE"; note: "back / no"; x: buttons.colRight; y: buttons.rowTop; width: buttons.colRightWidth; height: buttons.rowHeight }
            Key { code: plane.kFire; label: "FIRE"; note: "choose / yes"; strong: true; x: buttons.colRight; y: buttons.rowTop + buttons.rowHeight + 12; width: buttons.colRightWidth; height: 2 * buttons.rowHeight + 12 }
        }
    }

    // ---- on the home screen: only a way to full screen ----
    Rectangle {
        visible: plane.layoutState === 3
        x: plane.safeX + 20; width: plane.safeWidth - 40
        y: plane.safeY + plane.safeHeight - 58; height: 50; radius: 8
        color: "#8c1f14"
        Text { anchors.centerIn: parent; text: "Tap to play in full screen"; color: "white"; font.pixelSize: 26; font.bold: true }
    }

    // ---- the touches ----
    QtObject {                                    // the one finger of a unit that reports touches as a mouse
        id: single
        property bool pressed: false
        property real x: 0
        property real y: 0
        property real startX: 0
        property real startY: 0
    }
    MouseArea {                                   // gets only what the area above it leaves
        anchors.fill: parent
        onPressed: {
            single.startX = mouse.x; single.startY = mouse.y;
            single.x = mouse.x; single.y = mouse.y; single.pressed = true;
            plane.refresh(null);
        }
        onPositionChanged: { single.x = mouse.x; single.y = mouse.y; plane.refresh(null); }
        onReleased: { single.pressed = false; plane.refresh(null); }
        onCanceled: { single.pressed = false; plane.refresh(null); }
        onClicked: if (plane.layoutState === 3) plane.fullScreenAsked()
    }
    MultiPointTouchArea {
        anchors.fill: parent
        enabled: plane.full                       // on the home screen a plain tap is all there is
        minimumTouchPoints: 1; maximumTouchPoints: 5
        touchPoints: [TouchPoint { id: t0 }, TouchPoint { id: t1 }, TouchPoint { id: t2 }, TouchPoint { id: t3 }, TouchPoint { id: t4 }]
        onPressed: plane.refresh(null)
        onUpdated: plane.refresh(null)
        onReleased: plane.refresh(touchPoints)
        onCanceled: plane.refresh([t0, t1, t2, t3, t4])
    }
}
