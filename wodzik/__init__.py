import os

# numpy is used only for small single-threaded lookups; without this OpenBLAS
# reserves a work buffer per CPU core (hundreds of MB of committed memory).
for _var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_var, "1")

__version__ = "0.14.0"   # the only place of the version number: pyproject.toml and the installer read it
