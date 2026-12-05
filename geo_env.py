"""Import this before rasterio/geopandas/pyproj.

On this machine PostgreSQL/PostGIS sets PROJ_LIB and GDAL_DATA system-wide to
its own older PROJ database. That overrides the data bundled with the rasterio
and pyproj wheels, and EPSG lookups then fail (raster CRS reads as None).
Dropping those variables for this process makes the wheels use their own data.
"""
import os

for _var in ("PROJ_LIB", "PROJ_DATA", "GDAL_DATA"):
    os.environ.pop(_var, None)
