import ctypes

lib = ctypes.CDLL("libcuda.so.1")
print("cuInit ->", lib.cuInit(0))
n = ctypes.c_int()
print("cuDeviceGetCount ->", lib.cuDeviceGetCount(ctypes.byref(n)), n.value)
