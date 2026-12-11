"""Lets app/data.py (written for Streamlit) run without Streamlit: st.cache_* become plain in-process memoisation."""
import sys, types, functools, pickle

def _memo(fn):
    store = {}
    @functools.wraps(fn)
    def w(*a, **k):
        key = pickle.dumps((a, sorted(k.items())))
        if key not in store: store[key] = fn(*a, **k)
        return store[key]
    w.clear = store.clear
    return w

def _decorator(*dargs, **dkw):
    if len(dargs) == 1 and callable(dargs[0]) and not dkw: return _memo(dargs[0])
    return _memo

class _Cache:
    def __call__(self, *a, **k): return _decorator(*a, **k)
    def clear(self): CLEARS()
_registry = []
def CLEARS(): pass

def install():
    if "streamlit" in sys.modules and getattr(sys.modules["streamlit"], "_is_shim", False): return
    st = types.ModuleType("streamlit"); st._is_shim = True
    st.cache_data = _Cache(); st.cache_resource = _Cache()
    sys.modules["streamlit"] = st
