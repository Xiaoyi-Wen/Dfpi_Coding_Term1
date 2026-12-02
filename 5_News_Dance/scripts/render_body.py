import numpy as np, matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import PolyCollection
def draw(ax, v, f, angle=0.0, color=(0.85,0.85,0.88), light=(0.4,0.6,1.0)):
    c, s = np.cos(angle), np.sin(angle)
    x = v[:,0]*c + v[:,2]*s; z = -v[:,0]*s + v[:,2]*c; y = v[:,1]
    P = np.stack([x,y,z],1); tri = P[f]
    n = np.cross(tri[:,1]-tri[:,0], tri[:,2]-tri[:,0]); n /= np.linalg.norm(n,axis=1,keepdims=True)+1e-9
    vis = n[:,2] > 0                                  # 只画朝向镜头的面
    L = np.array(light); L = L/np.linalg.norm(L)
    sh = np.clip(n[vis] @ L, 0, 1)*0.75 + 0.25
    order = np.argsort(tri[vis][:,:,2].mean(1))       # 远的先画
    cols = np.array(color)[None]*sh[order,None]
    ax.add_collection(PolyCollection(tri[vis][order][:,:,:2], facecolors=cols, edgecolors=cols, linewidths=0.2))
    ax.set_xlim(x.mean()-80, x.mean()+80); ax.set_ylim(y.min()-10, y.min()+170)
    ax.set_aspect('equal'); ax.axis('off')
