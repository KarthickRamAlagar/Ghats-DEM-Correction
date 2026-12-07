# Data dictionary (generated from the golden dataset)

| column | unit | source | meaning | missing |
|---|---|---|---|---|
| `granule_id` |  |  |  | 0.0% |
| `source_date` |  |  |  | 0.0% |
| `source_year` |  |  |  | 0.0% |
| `rgt` |  |  |  | 0.0% |
| `cycle` |  |  |  | 0.0% |
| `ground_track` |  |  |  | 0.0% |
| `spot` |  |  |  | 0.0% |
| `beam_strength` | - | ICESat-2 ATL08 | strong (spots 1,3,5) or weak. | 0.0% |
| `latitude` |  |  |  | 0.0% |
| `longitude` |  |  |  | 0.0% |
| `elevation_ref` | m | ICESat-2 ATL08 | Terrain height of the 100 m land segment (h_te_best_fit): the reference we trust. | 0.0% |
| `h_te_uncertainty` | m | ICESat-2 ATL08 | Uncertainty of the terrain height. Used to weight least squares and to screen points. | 0.0% |
| `h_te_std` |  |  |  | 0.0% |
| `h_te_interp` |  |  |  | 0.0% |
| `atl08_terrain_slope` | m/m | ICESat-2 ATL08 | ATL08's own along-track terrain slope. | 0.0% |
| `n_te_photons` | count | ICESat-2 ATL08 | Terrain photons in the segment. | 0.0% |
| `h_canopy` | m | ICESat-2 ATL08 | ATL08's own canopy height of the segment (98th percentile relative height). | 54.7% |
| `n_ca_photons` |  |  |  | 0.0% |
| `terrain_flg` |  |  |  | 0.0% |
| `segment_landcover` |  |  |  | 0.0% |
| `segment_snowcover` |  |  |  | 0.0% |
| `night_flag` |  |  |  | 0.0% |
| `cloud_flag_atm` |  |  |  | 0.0% |
| `layer_flag` |  |  |  | 0.0% |
| `msw_flag` |  |  |  | 0.0% |
| `geoid` |  |  |  | 100.0% |
| `dem_h` |  |  |  | 0.0% |
| `datum_mode` |  |  |  | 0.0% |
| `raw_z` | m | CartoDEM | CartoDEM height at the point's pixel (the DEM being corrected). | 0.0% |
| `grad_east` | m/m | CartoDEM | Horn east gradient dz/dx, latitude-aware pixel size. Linear term of the Nuth-Kaab horizontal-shift model. | 1.2% |
| `grad_north` | m/m | CartoDEM | Horn north gradient dz/dy. With grad_east: dh = dx*gx + dy*gy + dz. | 1.2% |
| `slope_deg` | deg | CartoDEM | Slope angle atan(sqrt(gx^2+gy^2)). | 1.2% |
| `tan_slope` | m/m | CartoDEM | tan(slope). Slope-dependent noise model: RMS ~ a + b*tan_slope. | 1.2% |
| `aspect_sin` | - | CartoDEM | sin(aspect), aspect = downslope direction clockwise from north. | 1.2% |
| `aspect_cos` | - | CartoDEM | cos(aspect). | 1.2% |
| `profile_curvature` | 1/m | CartoDEM | Zevenbergen-Thorne curvature along the slope direction. | 1.2% |
| `plan_curvature` | 1/m | CartoDEM | Zevenbergen-Thorne curvature across the slope direction. | 1.2% |
| `tri` | m | CartoDEM | Riley terrain ruggedness index (3x3). | 1.2% |
| `tpi_5` | m | CartoDEM | Topographic position: height minus mean of a 5x5 window. | 0.2% |
| `tpi_15` | m | CartoDEM | Topographic position, 15x15 window. | 0.5% |
| `relief_5x5` |  |  |  | 0.0% |
| `relief_15x15` |  |  |  | 0.0% |
| `elev_mean_3x3` |  |  |  | 0.1% |
| `elev_std_3x3` |  |  |  | 0.1% |
| `slope_mean_5x5` |  |  |  | 1.2% |
| `slope_std_5x5` |  |  |  | 1.2% |
| `band_B02` |  |  |  | 16.8% |
| `band_B03` |  |  |  | 16.8% |
| `band_B04` |  |  |  | 16.8% |
| `band_B08` |  |  |  | 16.8% |
| `band_B11` |  |  |  | 16.8% |
| `band_B12` |  |  |  | 16.8% |
| `ndvi` | - | Sentinel-2 | Normalised difference vegetation index, dry-season median composite. | 16.8% |
| `ndwi` |  |  |  | 16.8% |
| `ndmi` |  |  |  | 16.8% |
| `evi` |  |  |  | 16.8% |
| `bsi` |  |  |  | 16.8% |
| `ndvi_mean_3x3` |  |  |  | 16.7% |
| `ndvi_std_3x3` |  |  |  | 16.7% |
| `s2_nobs` | count | Sentinel-2 | Cloud-free observations behind each composite pixel. | 0.0% |
| `wc_tree_frac` | fraction/class | ESA WorldCover 2021 | Share of each land-cover class in the 30 m cell (10 m source), or the modal class (wc_class). | 0.0% |
| `wc_shrub_frac` | fraction/class | ESA WorldCover 2021 | Share of each land-cover class in the 30 m cell (10 m source), or the modal class (wc_class). | 0.0% |
| `wc_grass_frac` | fraction/class | ESA WorldCover 2021 | Share of each land-cover class in the 30 m cell (10 m source), or the modal class (wc_class). | 0.0% |
| `wc_crop_frac` | fraction/class | ESA WorldCover 2021 | Share of each land-cover class in the 30 m cell (10 m source), or the modal class (wc_class). | 0.0% |
| `wc_built_frac` | fraction/class | ESA WorldCover 2021 | Share of each land-cover class in the 30 m cell (10 m source), or the modal class (wc_class). | 0.0% |
| `wc_water_frac` | fraction/class | ESA WorldCover 2021 | Share of each land-cover class in the 30 m cell (10 m source), or the modal class (wc_class). | 0.0% |
| `wc_class` | fraction/class | ESA WorldCover 2021 | Share of each land-cover class in the 30 m cell (10 m source), or the modal class (wc_class). | 0.0% |
| `cop_z` | m | Copernicus DEM GLO-30 | Independent second DEM (a surface model, includes canopy). | 0.0% |
| `cop_minus_carto` | m | derived | cop_z - raw_z: disagreement between the two DEMs, a free signal about local error. | 0.0% |
| `vv` |  |  |  | 0.4% |
| `vh` |  |  |  | 10.4% |
| `vv_vh_ratio` |  |  |  | 10.4% |
| `canopy_h` | m | user-supplied raster | Canopy height (GEDI/Landsat or ETH). Canopy bias model: error = -f * canopy_h, 0<=f<=1. | 11.9% |
| `tile_id` | - | derived | 1-degree tile, named by its south-west corner, e.g. N11E076. | 0.0% |
| `pixel_row` |  |  |  | 0.0% |
| `pixel_col` |  |  |  | 0.0% |
| `elevation_error_signed` | m | derived | elevation_ref - raw_z. Positive = CartoDEM too low. THE TARGET. Corrected DEM = raw_z + predicted error. | 0.0% |
| `region` | - | derived | Region key from config/regions.yaml (now one region: tamil_nadu). | 0.0% |
| `is_gross_outlier` |  |  |  | 0.0% |
| `aw_z` | m | Planetary Computer / University of Bristol | ALOS World 3D 30 m surface height in metres (JAXA), read at the point. A surface model: it includes treetops and roofs (m, Planetary Computer) | 0.0% |
| `nasa_z` | m | Planetary Computer / University of Bristol | NASADEM 30 m height in metres (reprocessed SRTM), read at the point (m, Planetary Computer) | 0.0% |
| `strip_id` |  |  |  | 0.0% |
| `is_frozen` |  |  |  | 0.0% |
