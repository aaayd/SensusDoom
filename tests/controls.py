#!/usr/bin/env python3
"""The touch controls of qml/, on a PC with Qt 6 (the unit has 5.1): which keys do fingers and a mouse give?

  python tests/controls.py [folder for pictures]     needs: pip install PySide6_Essentials"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ["WINDIR"], "Fonts"))
from PySide6.QtCore import QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtQuick import QQuickView
from PySide6.QtTest import QTest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "build", "controls")
os.makedirs(OUT, exist_ok=True)
app = QGuiApplication([])
view = QQuickView()
view.setResizeMode(QQuickView.SizeRootObjectToView)
view.resize(768, 1024)
view.setSource(QUrl.fromLocalFile(os.path.join(HERE, "qml", "main.qml")))
root = view.rootObject()
if not root:
    sys.exit("main.qml does not load: %s" % view.errors())
view.show()
got, asked, fails = [], [], []
root.gameKey.connect(lambda code, down: got.append((code, down)))
root.fullScreenAsked.connect(lambda: asked.append(1))
UP, DOWN, LEFT, RIGHT, SL, SR, USE, FIRE, RUN, MENU, MAP, WEAPON = 0xAD, 0xAF, 0xAC, 0xAE, 0xA0, 0xA1, 0xA2, 0xA3, 0xB6, 27, 9, 0x5D


def place(**p):
    for k, v in p.items():
        root.setProperty(k, v)
    app.processEvents()


def full():
    place(safeX=10, safeY=56, safeWidth=748, safeHeight=856, gameX=10, gameY=56, gameWidth=748, gameHeight=561, layoutState=4)


def keys(what, want):
    QTest.qWait(40)                                 # Qt 6 keeps a move back until the next frame
    ok = got == want
    print(("ok    " if ok else "FAIL  ") + what + ("" if ok else ": %s, not %s" % (got, want)))
    if not ok:
        fails.append(what)
    got.clear()


def picture(name, game):
    im = view.grabWindow()
    if game and os.path.isfile(game):
        p = QPainter(im)
        x, y, w, h = (root.property("game" + k) for k in ("X", "Y", "Width", "Height"))
        p.drawImage(x, y, QImage(game).scaled(w, h))
        p.end()
    im.save(os.path.join(OUT, name + ".png"))


finger = QTest.createTouchDevice()
stick, fire, use, menu, run_, game = QPoint(150, 764), QPoint(640, 800), QPoint(640, 670), QPoint(340, 680), QPoint(480, 764), QPoint(380, 300)
touch = lambda: QTest.touchEvent(view, finger)

place(safeX=8, safeY=320, safeWidth=748, safeHeight=576, gameX=160, gameY=499, gameWidth=444, gameHeight=333, layoutState=3)
QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, QPoint(300, 600))
keys("on the home screen a tap gives no key", [])
if asked != [1]:
    fails.append("full screen"); print("FAIL  a tap there asks for full screen")
picture("tile", sys.argv[2] if len(sys.argv) > 2 else "")

full()
for name, at, code in (("FIRE", fire, FIRE), ("USE", use, USE), ("MENU", menu, MENU), ("the picture", game, FIRE)):
    touch().press(1, at).commit(); touch().release(1, at).commit()
    keys("a finger on " + name, [(code, 1), (code, 0)])
touch().press(1, stick).commit()
keys("a finger at rest on the stick", [])
touch().move(1, stick + QPoint(0, -80)).commit()
keys("pushed up", [(UP, 1)])
touch().move(1, stick + QPoint(0, -80)).press(2, fire).commit()
keys("and a second finger fires while walking", [(FIRE, 1)])
picture("full", sys.argv[3] if len(sys.argv) > 3 else "")
touch().move(1, stick + QPoint(70, -70)).move(2, fire).commit()
keys("up and right", [(RIGHT, 1)])
touch().move(1, stick + QPoint(70, -70)).release(2, fire).commit()
keys("the second is lifted", [(FIRE, 0)])
touch().move(1, stick + QPoint(300, -20)).commit()
keys("sliding off the stick onto buttons is still the stick", [(UP, 0)])
touch().release(1, stick + QPoint(300, -20)).commit()
keys("lifted there", [(RIGHT, 0)])
for on in (1, 0):
    touch().press(1, run_).commit(); touch().release(1, run_).commit()
    keys("RUN stays %s" % ("on" if on else "off"), [(RUN, on)])
QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, stick + QPoint(-90, 0)) ; app.processEvents()
QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, stick + QPoint(-90, 0))
keys("a mouse left on the stick", [(LEFT, 1), (LEFT, 0)])
touch().press(1, fire).commit(); got.clear()
place(layoutState=3)
keys("leaving full screen lets go of everything", [(FIRE, 0)])
touch().release(1, fire).commit(); got.clear()
place(problem="W_Init: no WAD", layoutState=4)
picture("problem", "")
sys.exit("FAILED: %s" % fails if fails else 0)
