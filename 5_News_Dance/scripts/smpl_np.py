import numpy as np
class SMPL:
    def __init__(self, path):
        d = np.load(path)
        self.vt = d['v_template']; self.sd = d['shapedirs'][:, :, :10]; self.pd = d['posedirs']
        self.Jr = d['J_regressor']; self.W = d['weights']; self.f = d['f'].astype(np.int64)
        self.parents = d['kintree_table'][0].astype(np.int64); self.parents[0] = -1
        self.J = self.Jr @ self.vt
    @staticmethod
    def rodrigues(r):
        th = np.linalg.norm(r, axis=-1, keepdims=True) + 1e-8
        k = r / th; K = np.zeros(r.shape[:-1] + (3, 3))
        K[..., 0, 1], K[..., 0, 2], K[..., 1, 2] = -k[..., 2], k[..., 1], -k[..., 0]
        K = K - np.swapaxes(K, -1, -2)
        s, c = np.sin(th)[..., None], np.cos(th)[..., None]
        return np.eye(3) + s * K + (1 - c) * K @ K
    def __call__(self, pose72, trans=np.zeros(3), scale=1.0):
        R = self.rodrigues(pose72.reshape(24, 3))
        vp = self.vt + self.pd @ (R[1:] - np.eye(3)).reshape(-1)
        G = np.zeros((24, 4, 4))
        for i in range(24):
            T = np.eye(4); T[:3, :3] = R[i]
            p = self.parents[i]
            T[:3, 3] = self.J[i] - (self.J[p] if p >= 0 else 0)
            G[i] = T if p < 0 else G[p] @ T
        Jp = G[:, :3, 3].copy()
        A = G.copy(); A[:, :3, 3] -= np.einsum('nij,nj->ni', G[:, :3, :3], self.J)
        T = np.einsum('vn,nij->vij', self.W, A)
        v = np.einsum('vij,vj->vi', T[:, :3, :3], vp) + T[:, :3, 3]
        return (v + trans / scale) * scale, (Jp + trans / scale) * scale
