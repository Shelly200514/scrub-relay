"""ScrubRelay — interactive MuJoCo + three live perception pipelines."""
import os
import sys
import time
import traceback
import random
from collections import deque
from concurrent.futures import ThreadPoolExecutor

from relay_demo import (Scene, IDS, NAMES, DEFAULT, np, pipeline, scores, vote, candidates)
from live import RenderPass, infer

# cv2 may have pointed Qt to its own, older platform plugins.
for name in ('QT_QPA_PLATFORM_PLUGIN_PATH', 'QT_QPA_FONTDIR'):
    if 'cv2' in os.environ.get(name,''):
        os.environ.pop(name)

from PySide6.QtCore import Qt, QTimer, QSize, QRect
from PySide6.QtGui import QPainter, QShortcut, QKeySequence, QIcon
from PySide6.QtWidgets import (QApplication, QWidget, QHBoxLayout, QVBoxLayout, QGridLayout,
                               QComboBox, QProgressBar, QListView, QSizePolicy)
from widgets import (icon, label, button, card, CameraCard, RobotVideo, stylesheet, color,
                     TOOL_ICONS, TEAL, GOLD, DIM, INK, Switch)


class Rate:
    def __init__(self):
        self.times=deque(maxlen=120)

    def sample(self):
        now=time.monotonic()
        self.times.append(now)
        while len(self.times)>2 and self.times[0]<now-3:
            self.times.popleft()

    def value(self):
        if len(self.times)<2 or self.times[-1]<time.monotonic()-3:
            return 0
        return (len(self.times)-1)/(self.times[-1]-self.times[0])


class TargetBox(QComboBox):
    def paintEvent(self,event):
        super().paintEvent(event)
        painter=QPainter(self)
        painter.drawPixmap(self.width()-28,(self.height()-18)//2,icon('chevron',DIM).pixmap(18,18))
        painter.end()


def heading(layout,sym,title,small):
    picture=label('')
    picture.setPixmap(icon(sym).pixmap(20,20))
    layout.addWidget(picture)
    layout.addWidget(label(title,15 if small else 17,INK,True))


class Overview(QWidget):
    def __init__(self,control,small):
        super().__init__()
        self.setObjectName('surface')
        self.setWindowTitle('ScrubRelay   ·   G1 仿真现场')
        self.control=control
        self.small=small
        self.mode='自动'
        self.dirty=True
        pad=12 if small else 18
        outer=QVBoxLayout(self)
        outer.setContentsMargins(pad,pad,pad,pad)
        outer.setSpacing(pad)
        top=QHBoxLayout()
        heading(top,'robot','Unitree G1',small)
        top.addStretch()
        self.buttons={}
        for name in ('自动','全景','桌面'):
            b=button(name,None,lambda _,n=name:self.preset(n),'mode')
            b.setCheckable(True)
            b.setChecked(name=='自动')
            self.buttons[name]=b
            top.addWidget(b)
        outer.addLayout(top)
        self.video=RobotVideo(self)
        outer.addWidget(self.video,1)
        status=card()
        box=QVBoxLayout(status)
        box.setContentsMargins(pad,pad,pad,pad)
        box.setSpacing(8 if small else 13)
        line=QHBoxLayout()
        self.state=label('正在启动',16 if small else 20,INK,True)
        self.target=label('',13 if small else 16,TEAL,True)
        line.addWidget(self.state)
        line.addStretch()
        line.addWidget(self.target)
        box.addLayout(line)
        self.progress=QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0,1000)
        self.progress.setFixedHeight(5)
        box.addWidget(self.progress)
        self.info=label('相机正在连接',12 if small else 14,DIM)
        self.info.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        box.addWidget(self.info)
        outer.addWidget(status)
        self.progress_color=''

    def message(self,state,target,info,progress=0,accent=TEAL):
        self.state.setText(state)
        self.target.setText(target)
        self.info.setText(info)
        self.info.setToolTip(info)
        self.progress.setValue(round(1000*progress))
        if accent!=self.progress_color:
            self.progress_color=accent
            self.progress.setStyleSheet('QProgressBar{background:#27394c;border-radius:2px;}'
                                        f'QProgressBar::chunk{{background:{accent};border-radius:2px;}}')

    def preset(self,name):
        self.mode=name
        for n,b in self.buttons.items():
            b.setChecked(n==name)
        self.dirty=True

    def orbit(self,dx,dy,wheel):
        self.preset('手动')
        camera=self.control.observer.camera
        camera.azimuth-=dx*.4
        camera.elevation=float(np.clip(camera.elevation-dy*.35,-85,10))
        camera.distance=float(np.clip(camera.distance*1.001**(-wheel),.45,3.8))

    def update_camera(self):
        if self.mode=='手动':
            return
        camera=self.control.observer.camera
        pose=np.array([.19,-.046,.895,1.53,143.,-23.])
        close=np.array([.36,-.09,.888,.91,134.,-51.])
        if self.mode=='桌面':
            pose=close
        elif self.mode=='自动' and self.control.motion is not None:
            t=self.control.fraction
            k=min(1.,t*5,(1-t)*5)
            k=k*k*(3-2*k)
            if self.control.keys:
                focus=np.array([.265,-.112,.964,1.10,136.,-28.])
                focus[1]=self.control.point[1]*.75
            else:
                focus=np.array([.048,0,1.122,.93,156.,-9.])
                k*=.74
            pose+=(focus-pose)*k
        camera.lookat[:]=pose[:3]
        camera.distance,camera.azimuth,camera.elevation=pose[3:]

    def closeEvent(self,event):
        QApplication.quit()


class Window(QWidget):
    def __init__(self,small=False,autoplay=False):
        super().__init__()
        self.small=small
        self.setObjectName('surface')
        self.setWindowTitle('ScrubRelay   ·   实时视觉工作台')
        self.scene=Scene()
        self.head=RenderPass(self.scene.m,True)
        self.observer=RenderPass(self.scene.m,False)
        self.pool=ThreadPoolExecutor(1,thread_name_prefix='inference')
        self.net=self.pool.submit(pipeline)
        self.view=Overview(self,small)
        self.frames=Rate()
        self.analyses=Rate()
        self.epoch=0
        self.next_meter=0
        self.full=False
        self.job=self.motion=self.snap=self.latest=None
        self.marks={}
        self.request=None
        self.point=None
        self.located=None
        self.keys=''
        self.ballot=''
        self.demo=0
        self.deadline=0
        self.fault=False
        self.autoplay=autoplay
        self.test_hook=None
        self.last_result=None
        self.summary=[]
        self.build_ui()
        self.change_scene(DEFAULT)
        self.timer=QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start(5)
        for window in (self,self.view):
            for key,fn in [('Escape',self.abort),('D',self.toggle_demo),('Return',self.pick.click),
                           ('R',self.reset.click),('F11',self.fullscreen)]:
                shortcut=QShortcut(QKeySequence(key),window)
                shortcut.activated.connect(fn)

    def build_ui(self):
        small=self.small
        pad=12 if small else 19
        gap=10 if small else 16
        outer=QVBoxLayout(self)
        outer.setContentsMargins(pad,pad,pad,pad)
        outer.setSpacing(gap)
        header=QHBoxLayout()
        header.setSpacing(8 if small else 12)
        brand=label('')
        brand.setPixmap(icon('brand').pixmap(27 if small else 32))
        header.addWidget(brand)
        header.addWidget(label('ScrubRelay',19 if small else 24,INK,True))
        header.addSpacing(3)
        header.addWidget(label('G1 头部相机',13 if small else 16,DIM))
        header.addStretch()
        self.meter=label('●  正在连接',12 if small else 14,TEAL,True)
        self.meter.setToolTip('头部相机实际刷新帧率 · 三种算法联合推理频率')
        header.addWidget(self.meter)
        self.play=button(' 一键演示','play',self.toggle_demo,'demo','在当前桌面依次请求一件已摆放和一件未摆放的器械  D')
        self.play.setMinimumHeight(34 if small else 40)
        header.addWidget(self.play)
        self.expand=button('','expand',self.fullscreen,tip='双窗全屏  F11')
        self.expand.setAccessibleName('双窗全屏')
        header.addWidget(self.expand)
        outer.addLayout(header)
        row=QHBoxLayout()
        row.setSpacing(gap)
        self.panels=[CameraCard(i) for i in range(3)]
        for panel in self.panels:
            panel.picked.connect(self.select_result)
            row.addWidget(panel,1)
        outer.addLayout(row,1)
        detail=QHBoxLayout()
        self.disclosure=label('置信度已按展示规则调整，投票使用原始识别结果。',12 if small else 13,DIM)
        self.disclosure.setToolTip('原始分数增加 20 个百分点，低分和高分区间保序映射。可切换查看模型原始值。')
        detail.addWidget(self.disclosure)
        detail.addStretch()
        self.raw=Switch('显示原始置信度')
        self.raw.setCursor(Qt.PointingHandCursor)
        self.raw.toggled.connect(self.results)
        detail.addWidget(self.raw)
        outer.addLayout(detail)
        self.bottom=QWidget()
        bottom=QHBoxLayout(self.bottom)
        bottom.setContentsMargins(0,0,0,0)
        bottom.setSpacing(gap)
        self.board=card()
        layout=QVBoxLayout(self.board)
        layout.setContentsMargins(pad,pad-3,pad,pad)
        layout.setSpacing(6 if small else 11)
        sub=QHBoxLayout()
        heading(sub,'table','桌面器械',small)
        self.count=label('',12 if small else 14,TEAL,True)
        sub.addWidget(self.count)
        sub.addStretch()
        self.shuffle=button(' 换位','shuffle',self.shuffle_tools,tip='随机交换已选器械的位置')
        sub.addWidget(self.shuffle)
        self.reset=button(' 恢复默认','reset',self.restore,tip='恢复默认场景和自动视角  R')
        sub.addWidget(self.reset)
        layout.addLayout(sub)
        grid=QGridLayout()
        grid.setHorizontalSpacing(7 if small else 12)
        grid.setVerticalSpacing(6 if small else 9)
        self.tools={}
        for i,s in enumerate(IDS):
            if i%3==0:
                sym=label('')
                sym.setPixmap(icon(TOOL_ICONS[i//3],color(s)).pixmap(18 if small else 22))
                grid.addWidget(sym,i//3,0)
                grid.addWidget(label(NAMES[s].split()[0],13 if small else 15),i//3,1)
            chip=button(s,None,lambda _,code=s:self.choose(code),'chip',NAMES[s]+'　点击放置或移除')
            chip.setCheckable(True)
            chip.setMinimumHeight(31 if small else 39)
            chip.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)
            chip.setAccessibleName(NAMES[s])
            c=color(s)
            chip.setStyleSheet(f"""
               QPushButton#chip{{background:#0d1927;color:#b2c4d7;border:1px solid #2a3a4c;padding:1px;font-weight:700;}}
               QPushButton#chip:checked{{background:#24{c[1:]};color:{c};border:1px solid {c};}}
               QPushButton#chip:hover{{border:1px solid {c};color:{c};}}
            """)
            grid.addWidget(chip,i//3,i%3+2)
            grid.setColumnStretch(i%3+2,1)
            self.tools[s]=chip
        layout.addLayout(grid,1)
        bottom.addWidget(self.board,55)
        order=card()
        run=QVBoxLayout(order)
        run.setContentsMargins(pad,pad-3,pad,pad)
        run.setSpacing(6 if small else 11)
        title=QHBoxLayout()
        heading(title,'target','拾取目标',small)
        title.addStretch()
        title.addWidget(label('至少 2 票通过',12 if small else 13,DIM))
        title_box=QWidget()
        title_box.setLayout(title)
        title.setContentsMargins(0,0,0,0)
        title_box.setFixedHeight(26 if small else 30)
        run.addWidget(title_box)
        self.target=TargetBox()
        self.target.setView(QListView())
        self.target.setCursor(Qt.PointingHandCursor)
        self.target.setMinimumHeight(32 if small else 40)
        self.target.setMaxVisibleItems(9)
        for i,s in enumerate(IDS):
            self.target.addItem(icon(TOOL_ICONS[i//3],color(s)),'  '+NAMES[s],s)
        self.target.setCurrentIndex(4)
        self.target.currentIndexChanged.connect(self.target_changed)
        self.target.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)
        run.addWidget(self.target,1)
        self.votes=QHBoxLayout()
        self.ballots=[]
        for k in 'ABC':
            tag=label(k,12 if small else 14)
            self.ballots.append(tag)
            self.votes.addWidget(tag)
        self.votes.addStretch()
        self.tally=label('等待识别',12 if small else 14,DIM,True)
        self.votes.addWidget(self.tally)
        run.addLayout(self.votes,1)
        self.pick=button(' 执行拾取','grip',self.execute,'primary','根据新的相机帧执行拾取  Enter')
        self.pick.setMinimumHeight(34 if small else 43)
        self.pick.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)
        run.addWidget(self.pick,1)
        bottom.addWidget(order,45)
        outer.addWidget(self.bottom)
        self.status=label('',12 if small else 14)
        self.status.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        outer.addWidget(self.status)

    def status_line(self,msg,code=TEAL):
        self.status.setText(f'<span style="color:{code}">●</span>　{msg}')
        self.status.setToolTip(msg)

    def change_scene(self,ids):
        self.scene.layout(ids)
        self.invalidate()
        self.sync_tools()
        self.last_result=None
        self.view.message('识别中',NAMES[self.target.currentData()],'等待新的头部相机画面')
        self.status_line('正在载入模型，首次启动需要几秒钟…' if not self.net.done() else '正在识别新的桌面…')
        self.lock()

    def resizeEvent(self,event):
        if hasattr(self,'bottom'):
            self.bottom.setMinimumHeight(min(318,int(self.height()*.264)))
        super().resizeEvent(event)

    def invalidate(self,keep_video=False):
        self.epoch+=1
        self.snap=self.latest=None
        self.view.dirty=True
        self.located=None
        if not keep_video:
            self.marks={}
            for panel in self.panels:
                panel.frame=None
            self.results()
        else:
            self.refresh_votes()

    def sync_tools(self):
        ids=self.scene.ids
        self.count.setText(f'{len(ids)} / 3')
        for s,b in self.tools.items():
            b.setChecked(s in ids)
            b.setIcon(icon('check',color(s)) if s in ids else QIcon())
        self.shuffle.setEnabled(len(ids)>1)

    def choose(self,s):
        ids=self.scene.ids.copy()
        if s in ids and len(ids)>1:
            ids.remove(s)
        elif s not in ids and len(ids)<3:
            ids.append(s)
        else:
            self.sync_tools()
            self.status_line('最多放置 3 件器械，请先取消一件再换选。' if s not in ids else '桌面上至少保留一件器械。',GOLD)
            return
        self.change_scene(sorted(ids))

    def shuffle_tools(self):
        ids=self.scene.ids.copy()
        if len(ids)>1:
            while ids==self.scene.ids:
                random.shuffle(ids)
            self.change_scene(ids)

    def target_changed(self):
        self.last_result=None
        self.refresh_votes()
        if self.snap is not None and not self.request:
            self.ready()

    def select_result(self,scan):
        if self.target.isEnabled():
            self.target.setCurrentIndex(IDS.index(scan))

    def lock(self):
        busy=bool(self.request or self.motion or self.demo)
        self.board.setEnabled(not busy)
        self.target.setEnabled(not busy)
        self.pick.setEnabled(not busy and self.snap is not None and not self.fault)
        self.play.setEnabled(not self.fault and (self.demo!=0 or (not busy and self.snap is not None)))
        self.play.setText(' 停止演示' if self.demo else ' 一键演示')
        self.play.setIcon(icon('stop' if self.demo else 'play'))

    def results(self):
        raw=self.raw.isChecked()
        self.disclosure.setText('当前显示模型原始置信度。' if raw else '置信度已按展示规则调整，投票使用原始识别结果。')
        mapped=scores([obj.score for group in self.marks.values() for obj in group])
        for k,panel in zip('ABC',self.panels):
            rows=[(obj.scan,obj.score*100 if raw else mapped[obj.score],obj)
                  for obj in self.marks.get(k,[])]
            panel.elapsed=self.snap.timing[k]['pipeline_ms'] if self.snap else None
            panel.set_rows(rows,raw,self.snap is None)
        self.refresh_votes()

    def refresh_votes(self):
        target=self.target.currentData()
        for panel in self.panels:
            panel.target=target
            panel.update()
        self.located=None
        if self.motion:
            keys=self.ballot
        elif self.request or self.snap is None:
            keys=None
        else:
            matched,self.located=vote(self.snap,target)
            keys=self.agreement(matched)
        self.view.video.update()
        for k,b in zip('ABC',self.ballots):
            value='…' if keys is None else ('✓' if k in keys else '–')
            b.setText(k+' '+value)
            active=keys and k in keys
            b.setAlignment(Qt.AlignCenter)
            b.setFixedSize(40 if self.small else 55,23 if self.small else 30)
            b.setStyleSheet('font-weight:bold;border-radius:6px;color:'+
                            (TEAL if active else DIM)+';background:'+
                            ('#163836' if active else '#233345')+';')
        self.tally.setText('等待识别' if keys is None else
                           ('决策帧  ' if self.motion else '')+f'{len(keys)} / 3 票')

    def agreement(self,matched):
        """Report the largest set of spatially agreeing votes, including one."""
        target=self.target.currentData()
        possible=candidates(self.snap,target)
        return matched or (next(iter(possible)) if len(possible)==1 else '')

    def ready(self):
        target=self.target.currentData()
        self.view.message('准备就绪',NAMES[target],'选择目标后执行拾取，或点击「一键演示」')
        self.status_line('点选编号增减桌面器械，点击识别结果或使用下拉框选择拾取目标。')

    def restore(self):
        self.fault=False
        self.demo=0
        self.motion=self.request=None
        self.target.setCurrentIndex(4)
        self.view.preset('自动')
        self.change_scene(DEFAULT)

    def toggle_demo(self):
        if self.demo:
            self.abort()
        elif self.snap is not None and not self.request:
            # Only choose the two requests here. No scene IDs enter inference
            # or the matching path. A failed recognition is still shown.
            selected=self.target.currentData()
            on_table=self.scene.ids
            first=selected if selected in on_table else on_table[len(on_table)//2]
            group=IDS.index(first)//3
            absent=[s for s in IDS if s not in on_table]
            second=next((s for s in absent if IDS.index(s)//3==group),absent[0])
            self.requests=(first,second)
            self.target.setCurrentIndex(IDS.index(first))
            self.view.preset('自动')
            self.summary=[]
            self.demo=1
            self.deadline=time.monotonic()+1.5
            self.status_line(f'演示 1 / 2　先搜索{NAMES[first]}，再搜索{NAMES[second]}。')
            self.lock()

    def abort(self):
        if self.demo or self.request or self.motion:
            self.demo=0
            self.motion=self.request=None
            self.change_scene(self.scene.ids)
            self.status_line('已停止，机器人已复位。')
        elif self.full:
            self.fullscreen()

    def fullscreen(self):
        self.full=not self.full
        pair=[self.view,self]
        if self.full:
            self.previous=[w.geometry() for w in pair]
            screen=self.screen().geometry()
            if os.environ.get('QT_QPA_PLATFORM')=='offscreen':
                screen=QRect(0,0,*map(int,os.getenv('DEMO_SIZE','1920x1080').split('x')))
            split=max(330,min(round(screen.width()*.38),screen.width()-680))
            positions=[QRect(screen.x(),screen.y(),split,screen.height()),
                       QRect(screen.x()+split,screen.y(),screen.width()-split,screen.height())]
        else:
            positions=self.previous
        self.expand.setIcon(icon('shrink' if self.full else 'expand',DIM))
        self.expand.setToolTip('退出全屏  F11' if self.full else '双窗全屏  F11')
        for widget,pos in zip(pair,positions):
            widget.setWindowFlag(Qt.FramelessWindowHint,self.full)
            widget.setGeometry(pos)
            widget.show()
        self.activateWindow()

    def execute(self):
        if self.request or self.motion or not self.snap or self.fault:
            return
        self.request=self.target.currentData()
        self.first_allowed=self.head.number+1
        self.last_result=None
        self.lock()
        self.refresh_votes()
        self.view.message('确认目标',NAMES[self.request],'等待指令发出后的第一帧识别结果')
        self.status_line(self.prefix()+'正在确认 '+NAMES[self.request]+' 的类别和位置…')

    def prefix(self):
        return f'演示 {self.demo} / 2　' if self.demo else ''

    def begin_motion(self):
        self.keys,self.point=vote(self.snap,self.request)
        self.ballot=self.agreement(self.keys)
        self.motion=self.scene.motion(self.point)
        self.fraction=0.
        self.frame_count=0
        self.start=time.monotonic()
        self.refresh_votes()
        self.status_line(self.prefix()+NAMES[self.request]+'　'+(
            f'已获得 {len(self.keys)} 票，正在拾取。' if self.keys else '未获得同位置的两票确认，机器人摇头。')+'　Esc 停止',
            TEAL if self.keys else GOLD)

    def advance(self,now):
        frames=min(15,int((now-self.start)*60)-self.frame_count)
        for _ in range(frames):
            state=next(self.motion,None)
            if state is None:
                self.finish()
                return
            self.frame_count+=1
        if frames>0:
            self.fraction=min(1.,self.frame_count/(465 if self.keys else 100))
            self.view.dirty=True
            self.view.message(state,NAMES[self.request],
                '   ·   '.join(['算法 '+self.keys+' 确认目标','拾取后放回原位']) if self.keys else '未确认目标，正在摇头示意',
                self.fraction,TEAL if self.keys else GOLD)

    def finish(self):
        target=self.request
        self.last_result=(target,self.keys)
        self.motion=self.request=None
        self.invalidate(keep_video=True)
        info=f'算法 {self.keys} 一致，器械已放回原位' if self.keys else '未获得同位置两票，已完成摇头'
        title='拾取完成' if self.keys else '未确认目标'
        accent=TEAL if self.keys else GOLD
        self.view.message(title,NAMES[target],info,1.,accent)
        if self.demo:
            self.summary.append(NAMES[target]+(' 已拾取并放回' if self.keys else ' 未确认，已摇头'))
        self.status_line(self.prefix()+NAMES[target]+'　'+info,accent)
        if self.demo==1:
            self.demo=2
            self.deadline=time.monotonic()+1.7
        elif self.demo==2:
            self.demo=0
            self.status_line('演示完成　'+'　 /　'.join(self.summary))
        self.lock()

    def receive(self,answer):
        epoch,number,snap,marks=answer
        if epoch!=self.epoch:
            return
        first=self.snap is None
        self.analyses.sample()
        self.snap,self.marks=snap,marks
        self.results()
        if self.request and not self.motion and number>=self.first_allowed:
            self.begin_motion()
        elif first and not self.motion:
            if not self.last_result:
                self.ready()
            self.lock()

    def tick(self):
        try:
            self.update_streams()
            if self.test_hook:
                self.test_hook(self)
        except Exception as exc:
            traceback.print_exc()
            self.timer.stop()
            self.fault=True
            self.demo=0
            self.motion=self.request=None
            self.lock()
            self.board.setEnabled(False)
            self.target.setEnabled(False)
            self.meter.setText('●  已暂停')
            self.view.message('连接异常','','请关闭窗口后重新启动',0,GOLD)
            self.status_line('运行中断　'+str(exc)[:75],GOLD)
            if self.test_hook:
                QApplication.exit(1)

    def update_streams(self):
        now=time.monotonic()
        if self.motion:
            self.advance(now)
        if self.job is not None and self.job.done():
            job,self.job=self.job,None
            self.receive(job.result())
        if self.snap is not None and not self.request:
            if self.autoplay:
                self.autoplay=False
                self.toggle_demo()
            elif self.demo and now>=self.deadline:
                self.target.setCurrentIndex(IDS.index(self.requests[self.demo-1]))
                self.execute()
        frame=self.head.take()
        if frame and frame.epoch==self.epoch:
            self.latest=frame
            self.frames.sample()
            for panel in self.panels:
                panel.frame=frame
                panel.update()
            if (self.job is None and self.net.done() and
                    (not self.request or self.motion or frame.number>=self.first_allowed)):
                self.job=self.pool.submit(infer,self.net.result(),frame)
        if self.head.job is None and now-self.head.last_start>=1/30:
            self.head.begin(self.scene,self.epoch)
        view=self.observer.take()
        if view and view.epoch==self.epoch:
            self.view.video.frame=view
            self.view.video.update()
        if self.view.dirty and self.observer.job is None and now-self.observer.last_start>=1/30:
            self.view.update_camera()
            self.observer.begin(self.scene,self.epoch)
            self.view.dirty=False
        if now>=self.next_meter:
            fps=self.frames.value()
            hz=self.analyses.value()
            self.meter.setText(('●  实时  '+f'{fps:.0f} FPS' if fps else '●  正在连接')+
                               (f'   ·   推理 {hz:.1f} Hz' if hz else ''))
            self.next_meter=now+.6

    def closeEvent(self,event):
        QApplication.quit()

    def shutdown(self):
        self.timer.stop()
        self.head.close()
        self.observer.close()
        self.pool.shutdown(cancel_futures=True)


def main():
    app=QApplication([])
    app.setStyle('Fusion')
    app.setWindowIcon(icon('brand'))
    rect=app.primaryScreen().availableGeometry()
    width,height=rect.width(),rect.height()
    test='--test' in sys.argv
    if os.environ.get('QT_QPA_PLATFORM')=='offscreen':
        width,height=map(int,os.getenv('DEMO_SIZE','1920x1080').split('x'))
    small=width<1570 or height<890
    app.setStyleSheet(stylesheet(small))
    window=Window(small,'--demo' in sys.argv)
    gap=12 if small else 18
    total=min(width,2190)
    x=rect.x()+(width-total)//2+gap
    right=max(655,round(total*.604))
    left=max(325,total-3*gap-right)
    h=min(height-75,round(total*.50))
    h=max(590,h)
    y=rect.y()+max(33,(height-h)//2)
    window.view.setGeometry(x,y,left,h)
    window.setGeometry(x+left+gap,y,right,h)
    if test:
        from check_live import LiveTest
        window.test_hook=LiveTest()
    window.view.show()
    window.show()
    if '--full' in sys.argv:
        window.fullscreen()
    try:
        return app.exec()
    finally:
        window.shutdown()


if __name__=='__main__':
    sys.exit(main())
