import pickle, sys, numpy as np
class Stub:
    def __init__(self,*a,**k): pass
    def __setstate__(self, st): self.st = st
class U(pickle.Unpickler):
    def find_class(self, mod, name):
        if mod.startswith('chumpy'): return Stub
        return super().find_class(mod, name)
d = U(open(sys.argv[1],'rb'), encoding='latin1').load()
def arr(v):
    if isinstance(v, Stub):
        st = v.st
        return np.asarray(st['x'] if isinstance(st, dict) and 'x' in st else st)
    if hasattr(v, 'toarray'): return v.toarray()
    return np.asarray(v)
out = {}
for k, v in d.items():
    try:
        a = arr(v)
        if a.dtype != object: out[k] = a; print(k, a.shape, a.dtype)
        else: print('skip', k, type(v))
    except Exception as e: print('skip', k, e)
np.savez_compressed(sys.argv[2], **{k: out[k] for k in ['v_template','shapedirs','posedirs','J_regressor','weights','kintree_table','f']})
