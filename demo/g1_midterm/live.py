"""Non-blocking MuJoCo RGB-D capture and camera-aligned overlays."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from time import monotonic
import math
import numpy as np

from relay_demo import mj, cam, tabletop, IDS

cv = cam.cv2
W, H = cam.WIDTH, cam.HEIGHT


@dataclass
class Frame:
    epoch: int
    number: int
    start: float
    rgb: np.ndarray
    depth: np.ndarray
    calibration: dict
    rotation: np.ndarray


class RenderPass:
    """One GL context, one exclusive worker, one outstanding scene at most.

    Only the GUI thread touches simulation data. mjv_updateScene takes a snapshot
    before dispatch. No scene is overwritten until its previous read has finished.
    """
    def __init__(self, model, head):
        self.head = head
        self.pool = ThreadPoolExecutor(1, thread_name_prefix='head' if head else 'overview')
        self.scene = mj.MjvScene(model=model, maxgeom=512)
        self.opt = mj.MjvOption()
        self.opt.geomgroup[5] = 0
        self.opt.geomgroup[4] = int(not head)
        self.camera = mj.MjvCamera()
        if head:
            self.camera.type = mj.mjtCamera.mjCAMERA_FIXED
            self.camera.fixedcamid = model.camera('top').id
        self.number = 0
        self.job = None
        self.last_start = 0
        self.pool.submit(self._initialize, model).result()

    def _initialize(self, model):
        self.gl = mj.GLContext(W,H)
        self.gl.make_current()
        self.ctx = mj.MjrContext(model, mj.mjtFontScale.mjFONTSCALE_100)
        mj.mjr_setBuffer(mj.mjtFramebuffer.mjFB_OFFSCREEN, self.ctx)
        self.ctx.readDepthMap = mj.mjtDepthMap.mjDEPTH_ZEROFAR
        self.rect = mj.MjrRect(0,0,W,H)
        # MuJoCo's reversed-Z perspective projection, in optical-axis metres.
        near = np.float32(model.vis.map.znear * model.stat.extent)
        far = np.float32(model.vis.map.zfar * model.stat.extent)
        self.c = float(np.float32(.5)*((far+near)/(far-near))-np.float32(.5))
        self.d = float(np.float32(2)*far*near/(far-near)*np.float32(.5))

    def _close(self):
        self.ctx.free()
        self.gl.free()

    def close(self):
        self.pool.submit(self._close).result()
        self.pool.shutdown()

    def begin(self, sim, epoch):
        assert self.job is None
        self.number += 1
        self.last_start = monotonic()
        m, d = sim.m, sim.d
        calib = rot = None
        groups = m.geom_group.copy()
        # Parked meshes and geometry wholly outside the sensor frustum are
        # invisible but expensive to draw on a software OpenGL implementation.
        hide = d.geom_xpos[:,2] < -1.
        if not self.head:
            hide[m.geom("floor").id] = True
        if self.head:
            calib = cam.current_camera(mj,m,d)
            idx = self.camera.fixedcamid
            rot = d.cam_xmat[idx].reshape(3,3).copy()
            x,y,neg_z = ((d.geom_xpos - d.cam_xpos[idx]) @ rot).T
            dy = math.tan(math.radians(m.cam_fovy[idx])/2)
            dx = dy*W/H
            r = m.geom_rbound
            outside = ((neg_z>r) | (abs(x)>r*math.hypot(dx,1)-neg_z*dx)
                       | (abs(y)>r*math.hypot(dy,1)-neg_z*dy))
            hide |= outside & (m.geom_type == mj.mjtGeom.mjGEOM_MESH)
        try:
            m.geom_group[hide] = 5
            mj.mjv_updateScene(m,d,self.opt,None,self.camera,mj.mjtCatBit.mjCAT_ALL,self.scene)
        finally:
            m.geom_group[:] = groups
        if not self.head:
            style_overview(self.scene, m)
            left, right = self.scene.camera
            # Projection of the free camera, for the spectator's target callout.
            rot = np.column_stack((np.cross(left.forward,left.up),left.up,-left.forward))
            calib = {'position_m':(left.pos+right.pos)*.5,
                     'focal':H*left.frustum_near/(left.frustum_top-left.frustum_bottom)}
        self.job = self.pool.submit(self._draw, epoch, self.number, self.last_start, calib, rot)

    def _draw(self, epoch, number, start, calib, rot):
        rgb = np.empty((H,W,3),np.uint8)
        depth = np.empty((H,W),np.float32) if self.head else None
        mj.mjr_render(self.rect,self.scene,self.ctx)
        mj.mjr_readPixels(rgb,depth,self.rect,self.ctx)
        if self.head:
            # Read both from one exposure. Avoid a second full geometry pass.
            depth = (self.d/(depth[::-1].astype(np.float64)+self.c)).astype(np.float32)
        return Frame(epoch,number,start,rgb[::-1].copy(),depth,calib,rot)

    def take(self):
        if self.job is not None and self.job.done():
            job, self.job = self.job, None
            return job.result()
        return None


def style_overview(scene, model):
    """Studio lighting is confined to the spectator's view."""
    scene.flags[mj.mjtRndFlag.mjRND_HAZE] = 0
    for light in scene.lights[:scene.nlight]:
        if light.headlight:
            light.ambient[:] = [.21,.23,.27]
            light.diffuse[:] = [.26,.27,.31]
            light.specular[:] = [.18,.19,.2]
        else:
            light.pos[:] = [.65,-.8,2.1]
            light.dir[:] = [-.37,.48,-.795]
            light.diffuse[:] = [.52,.54,.57]
            light.ambient[:] = [.115,.125,.135]
    for g in scene.geoms[:scene.ngeom]:
        if g.objtype != mj.mjtObj.mjOBJ_GEOM:
            continue
        if g.type == mj.mjtGeom.mjGEOM_PLANE:
            g.rgba[:3] = [1.,1.,1.]
        elif g.type == mj.mjtGeom.mjGEOM_MESH:
            if model.geom_group[g.objid] == 2:
                g.rgba[:3] = [.72,.76,.79] if g.rgba[0]>.4 else [.15,.205,.26]
                g.specular = .45
            elif model.geom_group[g.objid] == 0:
                g.rgba[:3] = [.78,.81,.85]


@dataclass
class Mark:
    scan: str
    score: float
    xyz: np.ndarray

    def project(self, frame):
        """Reproject actual segmented pixels, suppress occluded or moved surfaces."""
        k = frame.calibration['intrinsics']
        local = (self.xyz - frame.calibration['position_m']) @ frame.rotation
        z = -local[:,2]
        u = np.rint(k['cx'] + k['fx']*local[:,0]/z).astype(np.int32)
        v = np.rint(k['cy'] - k['fy']*local[:,1]/z).astype(np.int32)
        valid = (z>0) & (u>=0) & (v>=0) & (u<W) & (v<H)
        u,v,z = u[valid],v[valid],z[valid]
        coherent = np.abs(frame.depth[v,u]-z) < .002
        u,v = u[coherent],v[coherent]
        if len(u)<max(12,len(self.xyz)*.22):
            return None
        x0,y0 = int(u.min()),int(v.min())
        mask = np.zeros((int(v.max())-y0+1,int(u.max())-x0+1),np.uint8)
        mask[v-y0,u-x0] = 255
        mask = cv.morphologyEx(mask,cv.MORPH_CLOSE,np.ones((3,3),np.uint8))
        contours,_ = cv.findContours(mask,cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE,offset=(x0,y0))
        return [cv.approxPolyDP(c,1.4,True).reshape(-1,2) for c in contours if cv.contourArea(c)>20]


def infer(net, frame):
    start = monotonic()
    image = cv.cvtColor(frame.rgb,cv.COLOR_RGB2BGR)
    pred,points,timing = net.process(image,frame.depth,frame.calibration,det_conf=cam.CONF)
    snap = tabletop(cam.Snapshot(image,pred,points,timing,(monotonic()-start)*1000))
    k = frame.calibration['intrinsics']
    marks = {}
    support = {}
    for method in 'ABC':
        marks[method] = []
        kept, positions = [], []
        pairs = zip(snap.predictions[method],snap.points[method])
        for obj, point in sorted(pairs,key=lambda item:item[0].label):
            # B/C share a detector. Back-project each mask once. A finger above
            # the table may pass a centroid-only check when it covers a tool.
            key = id(obj.mask)
            if key not in support:
                v,u = np.nonzero(obj.mask)
                z = frame.depth[v,u]
                local = np.column_stack(((u-k['cx'])*z/k['fx'], (k['cy']-v)*z/k['fy'], -z))
                xyz = local@frame.rotation.T + frame.calibration['position_m']
                height = xyz[:,2] - .825
                block = xyz[(height>.0003) & (height<.021)]
                valid = (len(block) >= .60*len(xyz) and len(block)>10 and
                         np.linalg.norm(block[:,:2].std(axis=0)) >= .008)
                support[key] = block if valid else None
            xyz = support[key]
            if xyz is None:
                continue
            kept.append(obj)
            positions.append(point)
            marks[method].append(Mark(IDS[obj.label],obj.score,xyz))
        snap.predictions[method]=kept
        snap.points[method]=positions
    return frame.epoch,frame.number,snap,marks
