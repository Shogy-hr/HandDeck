"""Pictures that change (the panel, SHOW HANDS) for SteamVR overlays, as DirectX 11 textures (Windows only).

SteamVR takes a texture through setOverlayTexture and copies it each time it is handed over, which is the way overlay
programs draw things that move. Pictures sent as raw pixels were refused after a while (RequestFailed), and a
picture in a file loads too slowly for a hand that moves. Only ctypes and the DirectX that comes with Windows: no
extra packages. The device is made on the graphics card SteamVR uses.
"""
import ctypes
from ctypes import POINTER, Structure, byref, c_long, c_size_t, c_ubyte, c_uint, c_ulong, c_ushort, c_void_p, c_wchar

D3D_DRIVER_TYPE_UNKNOWN = 0
D3D_DRIVER_TYPE_HARDWARE = 1
D3D_DRIVER_TYPE_WARP = 5
D3D11_SDK_VERSION = 7
D3D11_CREATE_DEVICE_BGRA_SUPPORT = 0x20
DXGI_FORMAT_R8G8B8A8_UNORM = 28
D3D11_USAGE_DEFAULT = 0
D3D11_BIND_SHADER_RESOURCE = 0x8

# vtable slots (d3d11.h / dxgi.h): IUnknown 0-2
_RELEASE = 2
_FACTORY1_ENUMADAPTERS1 = 12          # IDXGIFactory1::EnumAdapters1
_ADAPTER1_GETDESC1 = 10               # IDXGIAdapter1::GetDesc1
_DEVICE_CREATETEXTURE2D = 5           # ID3D11Device::CreateTexture2D
_CONTEXT_UPDATESUBRESOURCE = 48       # ID3D11DeviceContext::UpdateSubresource
_CONTEXT_FLUSH = 111                  # ID3D11DeviceContext::Flush
_CONTEXT_MAP, _CONTEXT_UNMAP, _CONTEXT_COPYRESOURCE = 14, 15, 47      # (read_back, for the test bench)


class GUID(Structure):
    _fields_ = [("Data1", c_ulong), ("Data2", c_ushort), ("Data3", c_ushort), ("Data4", c_ubyte * 8)]


def _guid(s):
    h = s.replace("-", "")
    return GUID(int(h[0:8], 16), int(h[8:12], 16), int(h[12:16], 16),
                (c_ubyte * 8)(*[int(h[16 + 2 * i:18 + 2 * i], 16) for i in range(8)]))


IID_IDXGIFactory1 = "770aae78-f26f-4dba-a829-253c83d1b387"


class LUID(Structure):
    _fields_ = [("LowPart", c_ulong), ("HighPart", c_long)]


class DXGI_ADAPTER_DESC1(Structure):
    _fields_ = [("Description", c_wchar * 128), ("VendorId", c_uint), ("DeviceId", c_uint), ("SubSysId", c_uint),
                ("Revision", c_uint), ("DedicatedVideoMemory", c_size_t), ("DedicatedSystemMemory", c_size_t),
                ("SharedSystemMemory", c_size_t), ("AdapterLuid", LUID), ("Flags", c_uint)]


class D3D11_MAPPED_SUBRESOURCE(Structure):
    _fields_ = [("pData", c_void_p), ("RowPitch", c_uint), ("DepthPitch", c_uint)]


class DXGI_SAMPLE_DESC(Structure):
    _fields_ = [("Count", c_uint), ("Quality", c_uint)]


class D3D11_TEXTURE2D_DESC(Structure):
    _fields_ = [("Width", c_uint), ("Height", c_uint), ("MipLevels", c_uint), ("ArraySize", c_uint),
                ("Format", c_uint), ("SampleDesc", DXGI_SAMPLE_DESC), ("Usage", c_uint), ("BindFlags", c_uint),
                ("CPUAccessFlags", c_uint), ("MiscFlags", c_uint)]


def _fn(obj, slot, restype, *argtypes):
    """A COM method of obj (a c_void_p) from its vtable."""
    vtbl = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
    proto = ctypes.WINFUNCTYPE(restype, c_void_p, *argtypes)
    f = proto(vtbl[slot])
    return lambda *a: f(obj, *a)


def _release(obj):
    if obj:
        _fn(obj, _RELEASE, c_ulong)()


def _factory():
    dxgi = ctypes.WinDLL("dxgi")
    dxgi.CreateDXGIFactory1.restype = ctypes.HRESULT
    dxgi.CreateDXGIFactory1.argtypes = [POINTER(GUID), POINTER(c_void_p)]
    factory = c_void_p()
    dxgi.CreateDXGIFactory1(byref(_guid(IID_IDXGIFactory1)), byref(factory))
    return factory


def adapters():
    """[(index, name, luid, dedicated video memory, software)] of the PC's graphics adapters."""
    out = []
    factory = _factory()
    try:
        enum = _fn(factory, _FACTORY1_ENUMADAPTERS1, ctypes.HRESULT, c_uint, POINTER(c_void_p))
        i = 0
        while i < 16:
            ad = c_void_p()
            try:
                enum(i, byref(ad))
            except OSError:                       # DXGI_ERROR_NOT_FOUND: no more
                break
            try:
                desc = DXGI_ADAPTER_DESC1()
                _fn(ad, _ADAPTER1_GETDESC1, ctypes.HRESULT, POINTER(DXGI_ADAPTER_DESC1))(byref(desc))
                luid = ((desc.AdapterLuid.HighPart & 0xFFFFFFFF) << 32) | (desc.AdapterLuid.LowPart & 0xFFFFFFFF)
                out.append((i, desc.Description, luid, int(desc.DedicatedVideoMemory), bool(desc.Flags & 2)))
            finally:
                _release(ad)
            i += 1
    finally:
        _release(factory)
    return out


class Device:
    """A small DirectX 11 device for overlay pictures, on the graphics card SteamVR uses: luid from IVRSystem
    getOutputDevice, else adapter from getDXGIOutputInfo, else the card with the most video memory (a laptop's
    built-in graphics would be the first one). warp = the software renderer (the test bench)."""

    def __init__(self, luid=None, adapter=None, warp=False):
        d3d11 = ctypes.WinDLL("d3d11")
        ad = c_void_p()
        self.name = "software (WARP)" if warp else "?"
        if not warp:
            pick = None
            try:
                found = adapters()
            except OSError:
                found = []
            if luid:
                pick = next((a for a in found if a[2] == luid), None)
            if pick is None and adapter is not None and adapter >= 0:
                pick = next((a for a in found if a[0] == adapter), None)
            if pick is None:
                hw = [a for a in found if not a[4]]
                pick = max(hw, key=lambda a: a[3]) if hw else None
            if pick is not None:
                self.name = pick[1]
                factory = _factory()
                try:
                    _fn(factory, _FACTORY1_ENUMADAPTERS1, ctypes.HRESULT, c_uint, POINTER(c_void_p))(pick[0], byref(ad))
                finally:
                    _release(factory)
        create = d3d11.D3D11CreateDevice
        create.restype = ctypes.HRESULT
        create.argtypes = [c_void_p, c_uint, c_void_p, c_uint, c_void_p, c_uint, c_uint,
                           POINTER(c_void_p), POINTER(c_uint), POINTER(c_void_p)]
        if warp:
            kind = D3D_DRIVER_TYPE_WARP
        else:
            kind = D3D_DRIVER_TYPE_UNKNOWN if ad else D3D_DRIVER_TYPE_HARDWARE
        self.dev, self.ctx, level = c_void_p(), c_void_p(), c_uint()
        try:
            create(ad if ad else None, kind, None, D3D11_CREATE_DEVICE_BGRA_SUPPORT, None, 0, D3D11_SDK_VERSION,
                   byref(self.dev), byref(level), byref(self.ctx))
        finally:
            _release(ad)
        self.level = level.value
        self._create = _fn(self.dev, _DEVICE_CREATETEXTURE2D, ctypes.HRESULT, POINTER(D3D11_TEXTURE2D_DESC),
                           c_void_p, POINTER(c_void_p))
        self._update = _fn(self.ctx, _CONTEXT_UPDATESUBRESOURCE, None, c_void_p, c_uint, c_void_p, c_void_p,
                           c_uint, c_uint)
        self._flush = _fn(self.ctx, _CONTEXT_FLUSH, None)
        self.textures = []

    def texture(self, w, h):
        """A w x h RGBA texture (c_void_p) for update() and setOverlayTexture."""
        desc = D3D11_TEXTURE2D_DESC(w, h, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_SAMPLE_DESC(1, 0),
                                    D3D11_USAGE_DEFAULT, D3D11_BIND_SHADER_RESOURCE, 0, 0)
        t = c_void_p()
        self._create(byref(desc), None, byref(t))
        self.textures.append(t)
        return t

    def release(self, tex):
        """A texture no longer used (the panel picture changed its size)."""
        if tex in self.textures:
            self.textures.remove(tex)
            _release(tex)

    def update(self, tex, rgba):
        """rgba: a C-contiguous uint8 array (h, w, 4) the size of the texture."""
        h, w = rgba.shape[:2]
        self._update(tex, 0, None, rgba.ctypes.data_as(c_void_p), w * 4, 0)
        self._flush()

    def read_back(self, tex, w, h):
        """The texture's pixels (h, w, 4): the test bench checks update() with it."""
        import numpy as np
        desc = D3D11_TEXTURE2D_DESC(w, h, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_SAMPLE_DESC(1, 0),
                                    3, 0, 0x20000, 0)                  # staging, CPU may read
        st = c_void_p()
        self._create(byref(desc), None, byref(st))
        try:
            _fn(self.ctx, _CONTEXT_COPYRESOURCE, None, c_void_p, c_void_p)(st, tex)
            ms = D3D11_MAPPED_SUBRESOURCE()
            _fn(self.ctx, _CONTEXT_MAP, ctypes.HRESULT, c_void_p, c_uint, c_uint, c_uint,
                POINTER(D3D11_MAPPED_SUBRESOURCE))(st, 0, 1, 0, byref(ms))
            try:
                buf = (c_ubyte * (ms.RowPitch * h)).from_address(ms.pData)
                a = np.frombuffer(buf, np.uint8).reshape(h, ms.RowPitch)[:, :w * 4].reshape(h, w, 4).copy()
            finally:
                _fn(self.ctx, _CONTEXT_UNMAP, None, c_void_p, c_uint)(st, 0)
        finally:
            _release(st)
        return a

    def close(self):
        for t in self.textures:
            _release(t)
        self.textures = []
        _release(self.ctx)
        _release(self.dev)
        self.ctx = self.dev = None
