"""Qt presentation widgets. Predicted overlays never look up a simulated object ID."""
from functools import lru_cache

from relay_demo import IDS, NAMES, np
from live import W, H
from PySide6.QtCore import Qt, QRectF, QSize, QPointF, Signal
from PySide6.QtGui import (QColor, QFont, QPen, QPainter, QPixmap, QIcon,
                           QImage, QPolygonF, QPainterPath, QLinearGradient)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget, QFrame, QLabel, QPushButton, QSizePolicy, QCheckBox

BG = '#0a111b'
PANEL = '#121e2c'
BORDER = '#26374a'
INK = '#f1f6fc'
DIM = '#a0b3c8'
TEAL = '#54e4c1'
BLUE = '#76b8ff'
GOLD = '#ffbe6a'
VIOLET = '#b7a0ff'
ACCENTS = (TEAL,GOLD,VIOLET)
METHODS = ('YOLO26n-seg','YOLO + ResNet18','YOLO + DeiT-Tiny')
CENTER = Qt.AlignCenter
LEFT = Qt.AlignLeft | Qt.AlignVCenter
RIGHT = Qt.AlignRight | Qt.AlignVCenter
ICONS = {
    'brand':'<path d="M3 9V5a2 2 0 0 1 2-2h4m6 0h4a2 2 0 0 1 2 2v4M3 15v4a2 2 0 0 0 2 2h4m6 0h4a2 2 0 0 0 2-2v-4"/><path stroke-width="3.5" d="M8 12h8m-4-4v8"/>',
    'play':'<path d="M6 4L20 12 6 20Z"/>',
    'stop':'<rect x="5" y="5" width="14" height="14" rx="2"/>',
    'check':'<path d="m5 12 4.5 4.5L19 7"/>',
    'reset':'<path d="M3 10a9 9 0 1 1 1.5 7M3 4v6h6"/>',
    'shuffle':'<path d="M3 6h3c5 0 7 12 12 12h3l-3-3m3 3-3 3M3 18h3c2 0 3-2 4-4m4-5q2-3 4-3h3l-3-3m3 3-3 3"/>',
    'table':'<rect x="3" y="5" width="18" height="12" rx="2"/><path d="M7 17v3m10-3v3M3 13h18"/>',
    'target':'<circle cx="12" cy="12" r="8"/><path d="M12 2v4m10 6h-4M2 12h4m6 10v-4"/><circle cx="12" cy="12" r="2"/>',
    'grip':'<path d="M8 3h8M12 3v5M5 13l4-5h6l4 5m-14 0v5l3 3m11-8v5l-3 3"/><path d="M10 15h4v4h-4z"/>',
    'robot':'<rect x="3" y="6" width="18" height="14" rx="4"/><path d="M12 3v3M8 12v2m8-2v2M1 11v4m22-4v4"/>',
    'knife':'<path d="m4 20 3-6L18 3l3 3-11 11-6 3Zm4-7 3 3m2-8 3 3"/>',
    'scissors':'<circle cx="5.5" cy="6" r="3.25"/><circle cx="5.5" cy="18" r="3.25"/><path d="m8 8 13 11M8 16 21 5"/>',
    'tweezers':'<path d="M3 20 17 3q1-1 3 1t1 3L4 21m10-13 2 2m-4 0 2 2"/>',
    'cam':'<path d="M4 7h3l2-3h6l2 3h3q2 0 2 2v9q0 2-2 2H4q-2 0-2-2V9q0-2 2-2Z"/><circle cx="12" cy="13" r="4"/>',
    'chevron':'<path d="m6 9 6 6 6-6"/>',
    'expand':'<path d="M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6"/>',
    'shrink':'<path d="M3 9h6V3m6 0v6h6m0 6h-6v6m-6 0v-6H3"/>',
}
TOOL_ICONS = ('knife','scissors','tweezers')


def color(s):
    return ACCENTS[IDS.index(s)//3]


def tint(code, alpha):
    c = QColor(code)
    c.setAlpha(alpha)
    return c


@lru_cache(maxsize=100)
def icon(name, code=TEAL):
    data = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
            f'stroke="{code}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">'
            +ICONS[name]+'</svg>').encode()
    svg = QSvgRenderer(data)
    pm = QPixmap(80,80)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    svg.render(p)
    p.end()
    return QIcon(pm)


@lru_cache(maxsize=100)
def font(size, bold=False, latin=False):
    f = QFont('DejaVu Sans' if latin else 'Noto Sans CJK SC')
    f.setPixelSize(size)
    f.setBold(bold)
    return f


def label(text, px=14, code=INK, bold=False):
    item=QLabel(text)
    item.setStyleSheet(f'color:{code};font-size:{px}px;font-weight:{700 if bold else 400};')
    return item


def button(text, sym, fn, style='minor', tip=''):
    b = QPushButton(text)
    b.setObjectName(style)
    b.setCursor(Qt.PointingHandCursor)
    if sym:
        b.setIcon(icon(sym, {'primary':BG,'demo':TEAL}.get(style,DIM)))
        b.setIconSize(QSize(17,17))
    b.clicked.connect(fn)
    b.setToolTip(tip)
    return b


def card():
    frame = QFrame()
    frame.setObjectName('card')
    return frame


def stylesheet(compact):
    px = 13 if compact else 15
    return f"""
    QWidget {{color:{INK};font:{px}px 'Noto Sans CJK SC';}}
    QWidget#surface {{background:{BG};}}
    QLabel {{background:transparent;}}
    QFrame#card {{background:{PANEL};border:1px solid {BORDER};border-radius:14px;}}
    QToolTip {{background:#21354a;color:{INK};border:1px solid #3c536d;padding:6px;}}
    QPushButton,QComboBox {{border:1px solid #33485d;background:#1a2a3b;
      border-radius:8px; padding:5px 10px;}}
    QPushButton:hover,QComboBox:hover {{background:#24394e;border-color:#537391;}}
    QPushButton:disabled,QComboBox:disabled {{color:#6e8095;background:#12202f;border-color:#253545;}}
    QPushButton:pressed {{background:#0f1926;}}
    QPushButton:focus,QComboBox:focus {{border-color:{TEAL};}}
    QPushButton#demo {{color:{TEAL};background:#10312f;border-color:#205b54;font-weight:700;}}
    QPushButton#demo:hover {{background:#18443e;}}
    QPushButton#minor {{border-color:transparent;background:transparent;color:{DIM};padding:3px 5px;}}
    QPushButton#minor:hover {{color:{INK};background:#1c2f41;}}
    QPushButton#minor:disabled {{color:#596c82;}}
    QPushButton#primary {{color:#042921;background:{TEAL};font-weight:700;border:0;font-size:{px+1}px;}}
    QPushButton#primary:hover {{background:#85f2d5;}}
    QPushButton#primary:pressed {{background:#37bfa7;}}
    QPushButton#primary:disabled {{background:#1c4546;color:#81a6ac;}}
    QPushButton#mode {{font-size:{px-1}px;padding:4px 9px;color:{DIM};border-color:transparent;background:transparent;}}
    QPushButton#mode:checked {{color:{TEAL};border:1px solid #205b54;background:#10312f;}}
    QPushButton#mode:hover {{background:#1c2f41;}}
    QComboBox {{padding:5px 12px;background:#0d1825;}}
    QComboBox::drop-down {{width:28px;border:none;}}
    QComboBox QAbstractItemView {{background:#162536;color:{INK};selection-background-color:#235350;
      selection-color:{INK};outline:0;border:1px solid #33495e; padding:4px;}}
    QComboBox QAbstractItemView::item {{height:31px;}}
    QCheckBox {{color:{DIM};spacing:7px;}}
    QCheckBox::indicator {{width:15px;height:15px;}}
    """


def box(p,rect,fill,r=8,stroke=None):
    p.setPen(QPen(QColor(stroke),1) if stroke else Qt.NoPen)
    p.setBrush(QColor(fill))
    p.drawRoundedRect(rect,r,r)


def text(p,rect,value,size=14,code=INK,bold=False,align=LEFT,latin=False):
    p.setPen(QColor(code))
    p.setFont(font(size,bold,latin))
    p.drawText(rect,align,value)


def image_of(rgb):
    return QImage(rgb.data,rgb.shape[1],rgb.shape[0],rgb.strides[0],QImage.Format_RGB888)


class Switch(QCheckBox):
    def sizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance(self.text())+47,24)

    def hitButton(self,pos):
        return self.rect().contains(pos)

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        y=(self.height()-18)/2
        box(p,QRectF(0,y,32,18),TEAL if self.isChecked() else '#3a5067',9)
        box(p,QRectF(17 if self.isChecked() else 3,y+3,12,12),BG if self.isChecked() else INK,6)
        p.setPen(QColor(TEAL if self.hasFocus() or self.underMouse() else DIM))
        p.drawText(self.rect().adjusted(40,0,0,0),LEFT,self.text())
        p.end()


class CameraCard(QWidget):
    """Draw a live feed, projected segmentation outlines and the latest inference table."""
    picked = Signal(str)

    def __init__(self,index):
        super().__init__()
        self.index=index
        self.frame=None
        self.rows=[]
        self.waiting=True
        self.raw=False
        self.target=''
        self.elapsed=None
        self.hitboxes=[]
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)
        self.setMinimumSize(194,242)
        self.setAccessibleName(METHODS[index])

    def mouseMoveEvent(self,event):
        inside=any(area.contains(event.position()) for area,_ in self.hitboxes)
        self.setCursor(Qt.PointingHandCursor if inside else Qt.ArrowCursor)

    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton:
            for rect,scan in self.hitboxes:
                if rect.contains(event.position()):
                    self.picked.emit(scan)
                    return

    def set_rows(self,rows,raw,waiting):
        self.rows=rows
        self.raw=raw
        self.waiting=waiting
        values='，'.join(f'{NAMES[s]} {score:.2f}%' for s,score,_ in rows)
        self.setAccessibleDescription(values or ('识别中' if waiting else '未检测到'))
        self.update()

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHints(QPainter.Antialiasing|QPainter.SmoothPixmapTransform)
        w,h=self.width(),self.height()
        size=max(12,min(16,round(w/21),int(h/22)))
        pad=max(10,int(w*.042))
        top=max(38,min(56,int(h*.127)))
        box(p,QRectF(.5,.5,w-1,h-1),PANEL,14,BORDER)
        side=min(28,top-14)
        badge=QRectF(pad,(top-side)/2,side,side)
        box(p,badge,'#22384a',7)
        text(p,badge,'ABC'[self.index],size,TEAL,True,CENTER,True)
        name=METHODS[self.index]
        title_size=min(size+1,round(w/18))
        text(p,QRectF(pad+side+9,0,w-2*pad-side-9,top),name,title_size,INK,True)
        if self.elapsed is not None and w>285:
            text(p,QRectF(0,0,w-pad,top),f'{self.elapsed:.0f} ms',size-3,DIM,False,RIGHT,True)
        # Keep all three rows stable even when the arm temporarily covers a tool.
        bottom=max(98,min(207,int(h*.34)))
        rect=QRectF(1,top,w-2,h-top-bottom)
        p.fillRect(rect,QColor('#0d1722'))
        if self.frame is not None:
            self.draw_feed(p,rect)
        else:
            text(p,rect,'相机启动中…',size,DIM,align=CENTER)
        y=rect.bottom()+3
        rh=(bottom-10)/4
        title='分类标签' if len(self.rows)<=3 else f'分类标签  3/{len(self.rows)}'
        text(p,QRectF(pad,y,w*.48,rh),title,size-1,DIM)
        text(p,QRectF(0,y,w-pad,rh),'原始置信度' if self.raw else '置信度',size-1,DIM,align=RIGHT)
        if not self.rows:
            text(p,QRectF(0,y+rh,w,3*rh),'识别中…' if self.waiting else '未检测到桌面器械',size,DIM,align=CENTER)
        self.hitboxes=[]
        for row,(scan,score,mark) in enumerate(self.rows[:3]):
            ry=y+(row+1)*rh
            self.hitboxes.append((QRectF(1,ry,w-2,rh),scan))
            col=color(scan)
            if scan==self.target:
                box(p,QRectF(6,ry+1,w-12,rh-2),tint(col,20),6)
            box(p,QRectF(pad,ry+rh/2-3.5,7,7),col,3.5)
            text(p,QRectF(pad+14,ry,112,rh),NAMES[scan],size,INK,scan==self.target)
            bx=pad+size*5.6+19
            bw=w-pad-size*4.9-bx
            if bw>=27:
                bar=QRectF(bx,ry+rh/2-2.5,bw,5)
                box(p,bar,'#2c3e50',2.5)
                bar.setWidth(bw*score/100)
                box(p,bar,col,2.5)
            text(p,QRectF(0,ry,w-pad,rh),f'{score:.2f}%',size,INK,True,RIGHT,True)
        p.end()

    def draw_feed(self,p,rect):
        frame=self.frame
        # Uniform scaling. Limit cropping in both axes for unusual window shapes.
        scale=min(max(rect.width()/W,rect.height()/H),1.19*min(rect.width()/W,rect.height()/H))
        area=QRectF(0,0,W*scale,H*scale)
        area.moveCenter(rect.center())
        p.save()
        p.setClipRect(rect)
        p.drawImage(area,image_of(frame.rgb))
        tags=[]
        for scan,_,mark in self.rows:
            contours=mark.project(frame)
            if not contours:
                continue
            col=color(scan)
            p.setBrush(tint(col,55))
            p.setPen(QPen(QColor(col),1.8 if scan==self.target else 1.15))
            for line in contours:
                xy=line*scale+[area.left(),area.top()]
                p.drawPolygon(QPolygonF([QPointF(float(a),float(b)) for a,b in xy]))
            points=np.vstack(contours)*scale+[area.left(),area.top()]
            center=(points[:,0].min()+points[:,0].max())*.5
            tw=max(32, min(44, self.width()*.14))
            left=max(rect.left()+3,min(rect.right()-tw-3,center-tw/2))
            y=max(rect.top()+3,float(points[:,1].min())-25)
            tag=QRectF(left,y,tw,20)
            if any(t.intersects(tag) for t in tags):
                tag.moveTop(min(rect.bottom()-22,points[:,1].max()+5))
            tags.append(tag)
            box(p,tag,'#101b28',5,col)
            text(p,tag,scan,11 if tw<36 else 12,col,True,CENTER,True)
        p.restore()


class RobotVideo(QWidget):
    def __init__(self,control):
        super().__init__()
        self.control=control
        self.frame=None
        self.setMinimumSize(278,220)
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip('拖动旋转，滚轮缩放，双击恢复自动视角')
        self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)

    def mousePressEvent(self,e):
        self.last=e.position()
        self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self,e):
        if e.buttons() & Qt.LeftButton:
            delta=e.position()-self.last
            self.last=e.position()
            self.control.orbit(delta.x(),delta.y(),0)

    def mouseReleaseEvent(self,e):
        self.setCursor(Qt.OpenHandCursor)

    def wheelEvent(self,e):
        self.control.orbit(0,0,e.angleDelta().y())

    def mouseDoubleClickEvent(self,e):
        self.control.preset('自动')

    def locator(self,p,area,scale):
        """Point to the latest majority estimate, never a scene mesh centre."""
        control=self.control.control
        if control.motion or control.located is None:
            return
        s=control.target.currentData()
        k=self.frame.calibration
        x,y,z=(control.located-k['position_m']) @ self.frame.rotation
        if z>=-.01:
            return
        factor=-scale*k['focal']/z
        anchor=area.center()+QPointF(factor*x,-factor*y)
        if not self.rect().adjusted(14,14,-14,-42).contains(anchor.toPoint()):
            return
        sign=1 if anchor.x()<self.width()*.7 else -1
        end=anchor+QPointF(33*sign,40 if anchor.y()<self.height()-100 else -40)
        col=color(s)
        p.setPen(QPen(QColor(col),1.5))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(anchor,12,12)
        p.drawLine(anchor+(end-anchor)*.24,end)
        tag=QRectF(end.x()-(0 if sign>0 else 47),end.y()-12,47,24)
        box(p,tag,'#0b1621',6,col)
        text(p,tag,s,13,col,True,CENTER,True)

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHints(QPainter.Antialiasing|QPainter.SmoothPixmapTransform)
        rect=QRectF(self.rect())
        path=QPainterPath()
        path.addRoundedRect(rect,14,14)
        p.setClipPath(path)
        p.fillRect(rect,QColor(PANEL))
        if self.frame is not None:
            scale=min(max(rect.width()/W,rect.height()/H),rect.width()/(W*.61))
            area=QRectF(0,0,W*scale,H*scale)
            area.moveCenter(rect.center())
            p.drawImage(area,image_of(self.frame.rgb))
            self.locator(p,area,scale)
            fade=QLinearGradient(0,rect.bottom()-65,0,rect.bottom())
            fade.setColorAt(0,tint(BG,0))
            fade.setColorAt(1,tint(BG,195))
            p.fillRect(QRectF(0,rect.bottom()-65,rect.width(),65),fade)
            text(p,QRectF(15,rect.bottom()-38,rect.width()-30,31),'拖动旋转   /   滚轮缩放',12,'#b4c4d7')
            text(p,QRectF(0,rect.bottom()-38,rect.width()-17,31),'MuJoCo',12,'#b4c4d7',True,RIGHT,True)
        else:
            text(p,rect,'正在加载 G1…',14,DIM,align=CENTER)
        p.end()
