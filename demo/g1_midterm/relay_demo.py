"""Interactive ScrubRelay simulation. All coordinates in metres."""
import os, sys, math, random
from pathlib import Path
from itertools import combinations
from xml.etree import ElementTree as ET

HERE = Path(__file__).resolve().parent
LOCAL = HERE / 'runtime'
ROOT = Path(os.getenv('SCRUBRELAY_ROOT', LOCAL if LOCAL.is_dir() else Path.home()/'Projects/ScrubRelay')).resolve()
sys.path[:0] = [str(HERE/'.deps'), str(ROOT)]
os.environ.setdefault('YOLO_CONFIG_DIR',str(HERE/'.yolo'))
import numpy as np
import mujoco as mj
from demo import camera_demo as cam
from scrub_relay.relay import Arm, blend

IDS = cam.SCANS
NAMES = {s: ('手术刀','手术剪','医用镊')[i//3]+' '+s for i,s in enumerate(IDS)}
DEFAULT = ['054','071','098']

def scores(values):
    # Reserve one hundredth per distinct score inside each band.
    result = {}
    for lo,hi in [(8501,8999),(9000,9999)]:
        group = sorted({v for v in values if (v < .70)==(lo==8501)})
        prev = lo-1
        for i,v in enumerate(group):
            base = 8501+498*v/.7 if v<.70 else (v+.20)*10000
            if v>=.8:
                base = 9500+400*(v-.8)/.2
            cap = (9900 if group[-1]>=.8 else hi)-len(group)+1+i
            prev = min(cap,max(prev+1,round(base)))
            result[v] = prev/100
    return result

def candidates(snapshot,target):
    points = {}
    for method in 'ABC':
        ps = snapshot.points[method]
        i,_ = cam.choose_target(snapshot.predictions[method],ps,target)
        if i is not None:
            points[method] = np.array(ps[i])
    return points

def vote(snapshot,target):
    points=candidates(snapshot,target)
    for n in (3,2):
        for keys in combinations(points,n):
            if all(np.linalg.norm(points[a]-points[b])<.035 for a,b in combinations(keys,2)):
                return ''.join(keys),np.mean([points[k] for k in keys],axis=0)
    return '',None

def build():
    path = ROOT/'models/unitree_g1'
    tree = ET.parse(path/'g1_with_hands.xml').getroot()
    tree.find('compiler').set('meshdir',str(path/'assets'))
    tree.remove(tree.find('keyframe'))
    src = ET.parse(cam.SCENE).getroot()
    tree.append(src.find('visual'))
    ET.SubElement(tree.find("visual"),"rgba",fog=".085 .14 .195 1")
    asset=tree.find('asset')
    asset.extend(ET.fromstring("""<studio>
    <texture type="skybox" builtin="flat" rgb1=".11 .18 .25" rgb2=".11 .18 .25" width="256" height="256"/>
    <texture name="grid" type="2d" builtin="checker" mark="edge" markrgb=".16 .26 .34"
             rgb1=".085 .135 .184" rgb2=".083 .132 .18" width="256" height="256"/>
    <material name="floor_grid" emission=".30" texture="grid" texrepeat="2 2" texuniform="true" specular="0"/>
    <material name="indicator" rgba=".20 .86 .82 1" emission=".75"/>
    <material name="edge" rgba=".41 .68 .72 1" specular=".08"/>
    <material name="graphite" rgba=".135 .19 .27 1" specular=".28"/>
    </studio>"""))
    for mesh in src.findall('asset/mesh'):
        mesh.set('file',str((cam.SCENE.parent/mesh.get('file')).resolve()))
        tree.find('asset').append(mesh)
    w = tree.find('worldbody')
    pelvis = w.find("body[@name='pelvis']")
    pelvis.remove(pelvis.find('freejoint'))
    torso = pelvis.find(".//body[@name='torso_link']")
    head = ET.SubElement(torso,'body',name='demo_head',pos='0 0 .3')
    for g in torso.findall("geom[@mesh='head_link']"):
        torso.remove(g)
        g.set('pos','.0039635 0 -.344')
        head.append(g)
    # The original perception adapter uses the name "top" for its RGB-D stream.
    ET.SubElement(head,'camera',name='top',pos='.105 0 .125',
                  xyaxes='-.36 -.93 0 .79 -.31 .54',fovy='48')
    # Group 4 is reserved for spectator details. It is never in the RGB-D stream.
    head.extend(ET.fromstring("""<visor>
    <geom group="4" type="ellipsoid" pos=".014 0 .093" size=".052 .052 .067" rgba=".045 .085 .125 1"/>
    <geom group="4" type="capsule" fromto=".066 -.021 .105 .066 .021 .105" size=".0026" material="indicator"/>
    </visor>"""))
    wrist = torso.find(".//body[@name='right_wrist_yaw_link']")
    ET.SubElement(wrist,'site',name='tcp',pos='.145 .045 0',size='.001')
    w.extend(ET.fromstring("""<scene>
    <light castshadow="false" pos=".35 -.1 1.8" dir="0 0 -1" diffuse=".58 .58 .58" ambient=".28 .28 .28" specular=".1 .1 .1"/>
    <geom name="floor" type="plane" size="3 3 .05" rgba=".15 .21 .27 1"/>
    <geom name="worktop" type="box" pos=".415 0 .805" size=".235 .43 .02" rgba=".20 .36 .39 1"/>
    <geom name="stand" type="box" pos=".44 0 .40" size=".075 .22 .39" rgba=".32 .43 .49 1"/>
    <geom group="4" type="plane" pos="0 0 .001" size="0 0 .05" material="floor_grid"/>
    <geom group="4" type="box" pos=".415 0 .790" size=".238 .433 .012" material="graphite"/>
    <geom group="4" type="box" pos=".415 0 .804" size=".236 .431 .0014" material="indicator"/>
    <geom group="4" type="box" pos=".44 0 .734" size=".080 .226 .041" material="graphite"/>
    <geom group="4" type="box" pos=".44 0 .693" size=".078 .224 .002" material="edge"/>
    <geom group="4" type="box" pos=".44 0 .03" size=".16 .32 .03" material="graphite"/>
    </scene>"""))
    for x,dx in [(.195,1),(.635,-1)]:
        for y,dy in [(.415,-1),(-.415,1)]:
            for ex,ey in [(dx*.044,0),(0,dy*.044)]:
                ET.SubElement(w,'geom',type='capsule',group='4',material='edge',
                              size='.0015',fromto=f'{x} {y} .825 {x+ex} {y+ey} .825')
    for decoration in w.findall(".//geom[@group='4']"):
        decoration.attrib.update(contype="0",conaffinity="0",density="0")
    for b in src.findall('worldbody/body'):
        b.set('mocap','true')
        b.find('geom').set('rgba','.69 .69 .69 1')
        w.append(b)
    return mj.MjModel.from_xml_string(ET.tostring(tree,encoding='unicode'))

class Scene:
    def __init__(self):
        self.m = build()
        self.d = mj.MjData(self.m)
        self.head = self.m.body('demo_head')
        self.layout(DEFAULT)

    def pos(self,s):
        return self.d.mocap_pos[self.m.body('tool_'+s).mocapid[0]]

    def layout(self,ids):
        if not 1<=len(ids)<=3 or len(set(ids))!=len(ids) or not set(ids)<=set(IDS):
            raise ValueError('请选择 1 至 3 件不同器械')
        self.ids = list(ids)
        mj.mj_resetData(self.m,self.d)
        self.head.quat[:] = [1,0,0,0]
        for side,angle in [('right',-1.1),('left',.25)]:
            self.d.joint(side+'_shoulder_roll_joint').qpos[0]=angle
            self.d.joint(side+'_elbow_joint').qpos[0]=-.22 if side=='right' else 1.15
        for s in IDS:
            self.pos(s)[:] = [0,0,-2]
        for s,y in zip(ids,{1:[-.1],2:[-.18,-.04],3:[-.235,-.115,-.005]}[len(ids)]):
            self.pos(s)[:] = [.34,y,.815]
        mj.mj_forward(self.m,self.d)

    def motion(self,point):
        m,d = self.m,self.d
        if point is None:
            a=0
            for b in [.35,-.35,.25,-.25,0]:
                for i in range(1,21):
                    t=(a+(b-a)*blend(i/20))/2
                    self.head.quat[:] = [math.cos(t),0,0,math.sin(t)]
                    mj.mj_forward(m,d)
                    yield '摇头'
                a=b
            return
        obj=min((self.pos(s) for s in self.ids),key=lambda p:np.linalg.norm(p-point))
        if np.linalg.norm(obj-point)>.065:
            raise ValueError('识别坐标偏离器械，请重新识别')
        arm=Arm(m,d)
        grip=point.copy()
        grip[2]=.845
        up=np.array([0,0,.105])
        for state,steps in [('靠近',arm.move(grip+up)),('下降',arm.move(grip,40)),('合拢',arm.hand(True))]:
            for _ in steps:
                yield state
        initial=obj.copy()
        offset=initial-arm.position()
        for state,goal in [('拾取',grip+up),('放回',grip)]:
            for _ in arm.move(goal):
                obj[:]=arm.position()+offset
                mj.mj_forward(m,d)
                yield state
            if state=='拾取':
                for _ in range(55):
                    yield '展示'
        obj[:]=initial
        for state,steps in [('松开',arm.hand(False)),('撤回',arm.move(grip+up)),('复位',arm.pose(arm.home,70))]:
            for _ in steps:
                yield state

def pipeline():
    import torch
    from evaluation.predictors import Pipelines
    torch.set_num_threads(4)
    from ultralytics.utils import LOGGER
    # The original frozen detector supplies half=False on every prediction.
    # Keep a single deprecation notice instead of logging twice for every frame.
    seen=set()
    def once(record):
        message=record.getMessage()
        if "'half' is deprecated" not in message:
            return True
        if message in seen:
            return False
        seen.add(message)
        return True
    LOGGER.addFilter(once)
    return Pipelines(*cam.formal_weights(),device='cuda' if torch.cuda.is_available() else 'cpu',
                     imgsz=960,nms_iou=.7,max_det=30)

def tabletop(snap):
    for k in 'ABC':
        pairs=[(o,p) for o,p in zip(snap.predictions[k],snap.points[k])
               if p is not None and .22<p[0]<.50 and -.32<p[1]<.12 and .8251<p[2]<.87]
        snap.predictions[k]=[o for o,p in pairs]
        snap.points[k]=[p for o,p in pairs]
    return snap
