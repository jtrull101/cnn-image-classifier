import ctypes, glob, sys

sys.path.insert(0, "/app/site-packages")
for pat in [
    "cuda_runtime/lib/libcudart.so.12",
    "cublas/lib/libcublas.so.12",
    "cudnn/lib/libcudnn.so.9",
    "cufft/lib/libcufft.so.11",
    "cusolver/lib/libcusolver.so.11",
    "cusparse/lib/libcusparse.so.12",
    "nvjitlink/lib/libnvJitLink.so.12",
    "cuda_nvrtc/lib/libnvrtc.so.12",
]:
    for f in glob.glob(f"/app/site-packages/nvidia/{pat}*"):
        try:
            ctypes.CDLL(f)
            print("ok  ", f.split("nvidia/")[1])
        except OSError as e:
            print("FAIL", f.split("nvidia/")[1], str(e)[:120])
        break
    else:
        print("missing", pat)
