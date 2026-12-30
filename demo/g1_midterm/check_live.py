"""Bounded GUI acceptance test, driven by actual frames rather than fixed sleeps."""
from pathlib import Path
import time
import os
import numpy as np
from PySide6.QtWidgets import QApplication
from relay_demo import DEFAULT, vote

class LiveTest:
    def __init__(self):
        self.phase='boot'
        self.start=time.monotonic()
        self.samples=set()
        self.different=0
        self.steps=[]
        self.moving=False
        self.out=Path(os.getenv('DEMO_TEST_DIR','work/acceptance'))
        self.out.mkdir(exist_ok=True,parents=True)

    def __call__(self,w):
        now=time.monotonic()
        assert now-self.start<85,'Live test timeout'
        if self.phase=='boot' and w.snap and w.view.video.frame and 'Hz' in w.meter.text():
            print('Ready',w.size(),w.view.size(),w.meter.text(),flush=True)
            assert w.located is not None
            assert all(len(p.rows)==3 and all(row[1]>85 for row in p.rows) for p in w.panels)
            w.grab().save(str(self.out/'panel.png'))
            w.view.grab().save(str(self.out/'robot.png'))
            if os.getenv('ONLY_SCREEN'):
                QApplication.quit()
                return
            w.raw.click()
            assert all(p.raw and all(np.isclose(score,obj.score*100) for _,score,obj in p.rows)
                       for p in w.panels)
            w.raw.click()
            w.tools['058'].click()
            assert w.scene.ids==DEFAULT
            w.tools['054'].click()
            w.tools['098'].click()
            w.tools['071'].click()
            assert w.scene.ids==['071']
            w.tools['063'].click()
            before=w.scene.ids.copy()
            w.shuffle.click()
            assert w.scene.ids==before[::-1]
            assert w.snap is None and not w.pick.isEnabled()
            self.phase='changed'
        elif self.phase=='changed' and w.snap and w.latest:
            assert w.scene.ids==['071','063']
            assert vote(w.snap,'054')[1] is None and vote(w.snap,'063')[1] is not None
            assert w.latest.epoch==w.epoch
            w.view.buttons['桌面'].click()
            w.target.setCurrentIndex(3)
            w.pick.click()
            assert w.request=='063' and w.motion is None
            self.phase='abort'
        elif self.phase=='abort' and w.motion:
            assert w.keys and not w.pick.isEnabled()
            w.abort()
            assert not w.request and not w.motion
            w.reset.click()
            assert w.scene.ids==DEFAULT
            w.expand.click()
            self.since=now
            self.phase='restore'
        elif self.phase=='restore' and w.snap and now-self.since>.5:
            assert w.isVisible() and w.view.isVisible()
            w.expand.click()
            self.phase='start'
            self.since=now
        elif self.phase=='start' and now-self.since>.4:
            assert w.play.isEnabled()
            print('controls, stale-frame invalidation, abort, reset, full screen OK',flush=True)
            w.play.click()
            self.phase='demo'
        elif self.phase=='demo':
            if w.motion and w.latest:
                if not self.moving:
                    self.moving=True
                    self.since=now
                    self.analyses=0
                    self.last=w.snap
                    self.previous=w.latest.rgb
                    self.captured=False
                    self.rotations=[]
                    self.high=0
                    self.different=0
                if self.last is not w.snap:
                    self.analyses+=1
                    self.last=w.snap
                assert all(p.frame is w.latest for p in w.panels)
                if w.latest.number not in self.samples:
                    self.samples.add(w.latest.number)
                    if np.any(self.previous[::10,::10]!=w.latest.rgb[::10,::10]):
                        self.different+=1
                    self.previous=w.latest.rgb
                    self.rotations.append(w.latest.calibration['position_m'][1])
                self.high=max(self.high,w.scene.pos('071')[2])
                if .43<w.fraction<.60 and not self.captured:
                    self.captured=True
                    w.grab().save(str(self.out/f'action{w.demo}.png'))
                    w.view.grab().save(str(self.out/f'view{w.demo}.png'))
            elif self.moving and w.last_result:
                duration=now-self.since
                print('Motion',w.last_result,len(self.samples),'frames',self.different,'changed',
                      self.analyses,'inferences',round(duration,2),'s',flush=True)
                assert len(self.samples)>5 and self.different>4 and self.analyses>=1
                if not self.steps:
                    assert w.keys and self.high>.9
                else:
                    assert not w.keys and min(self.rotations)<-.02 and max(self.rotations)>.02
                self.steps.append(w.last_result[0])
                self.moving=False
                self.samples.clear()
                if len(self.steps)==2:
                    assert self.steps==['071','063']
                    self.phase='done'
        elif self.phase=='done' and w.snap and w.view.video.frame:
            assert w.pick.isEnabled() and w.play.isEnabled() and len(w.summary)==2
            assert w.view.video.frame.epoch==w.epoch and w.latest.epoch==w.epoch
            print('PASS',w.summary,flush=True)
            QApplication.quit()
